"""Reel Studio API (FastAPI). Run: uvicorn app.main:app --port 8000 (from backend/)."""
from __future__ import annotations

import base64
import secrets
import shutil
import time
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ffutil, jobs, schema, storage
from .assistant import planner
from .assistant.ops import describe_ops, run_ops
from .audio.enhance import PRESETS as AUDIO_PRESETS
from .captions.ass import CAPTION_PRESETS, STICKER_LABELS
from .captions.fonts import FONTS
from .captions.transcribe import MODEL_SIZES
from .config import (FONTS_DIR, FRONTEND_DIST, MAX_UPLOAD_MB, STUDIO_PASSWORD, STUDIO_USER, WHISPER_MODEL,
                     hw_encoders, rnnoise_available)
from .media.ingest import AUDIO_EXT, IMAGE_EXT, VIDEO_EXT, ingest, save_upload
from .render import export as exporter
from .render.graph import TRANSITIONS
from .schema import ASPECTS, normalize_project, uid
from .vision.analyze import analyze_asset
from .vision.luts import LOOKS

app = FastAPI(title="Reel Studio", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


def _authorized(header: str) -> bool:
    if not header.startswith("Basic "):
        return False
    try:
        user, _, pw = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except Exception:
        return False
    return secrets.compare_digest(user.encode(), STUDIO_USER.encode()) & \
        secrets.compare_digest(pw.encode(), STUDIO_PASSWORD.encode())


@app.middleware("http")
async def guard(request: Request, call_next):
    """Password protection (when STUDIO_PASSWORD is set) and an upload size limit."""
    if STUDIO_PASSWORD and request.url.path != "/healthz" \
            and not _authorized(request.headers.get("authorization", "")):
        return Response("Sign in required", status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="Reel Studio", charset="UTF-8"'})
    size = request.headers.get("content-length")
    if size and size.isdigit() and int(size) > MAX_UPLOAD_MB * 1024 * 1024:
        return JSONResponse({"detail": f"File too large (limit {MAX_UPLOAD_MB} MB)"}, status_code=413)
    return await call_next(request)


@app.get("/healthz")
def healthz():
    """Unauthenticated liveness check for hosting platforms."""
    return {"ok": True}


def _project_or_404(pid: str) -> dict:
    try:
        return storage.load_project(pid)
    except KeyError:
        raise HTTPException(404, "Project not found")


def _full(pid: str, project: dict | None) -> dict:
    """The project sent by the editor (unsaved edits included) plus the server's media library."""
    _project_or_404(pid)
    p = normalize_project(project) if project else storage.load_project(pid)
    p["id"] = pid
    p["assets"] = storage.load_assets(pid)
    return p


# ------------------------------------------------------------------ meta

@app.get("/api/health")
def health():
    from .assistant.planner import claude_available
    from .anims.render import available
    anim_ok, anim_why = available()
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None, "gpuEncoders": hw_encoders(),
            "animations": anim_ok, "animationsNote": anim_why,
            "whisperModel": WHISPER_MODEL, "rnnoise": rnnoise_available(), "claude": claude_available(),
            "aiVisuals": __import__("app.ai.visuals", fromlist=["status"]).status(),
            "aiVideo": __import__("app.ai.videos", fromlist=["status"]).status()}


@app.get("/api/catalog")
def catalog():
    return {
        "aspects": list(ASPECTS), "captionPresets": CAPTION_PRESETS, "looks": LOOKS, "transitions": TRANSITIONS,
        "stickers": STICKER_LABELS, "fonts": list(FONTS), "fontFiles": FONTS, "audioPresets": AUDIO_PRESETS,
        "exportPresets": exporter.PRESETS, "resolutions": list(exporter.RESOLUTIONS), "whisperModels": MODEL_SIZES,
        "ops": describe_ops(),
        "fx": __import__("app.fx.catalog", fromlist=["catalog"]).catalog(),
        "animations": __import__("app.anims.render", fromlist=["catalog"]).catalog(),
        "sfx": __import__("app.audio.sfx_library", fromlist=["catalog"]).catalog(),
        "editStyles": {k: {kk: vv for kk, vv in v.items() if kk != "kinds"} for k, v in
                       __import__("app.assistant.auto_reel", fromlist=["STYLES"]).STYLES.items()},
        "defaults": {"clip": schema.DEFAULT_CLIP, "overlay": schema.DEFAULT_OVERLAY_CLIP,
                     "audio": schema.DEFAULT_AUDIO_CLIP, "text": schema.DEFAULT_TEXT,
                     "stickers": schema.DEFAULT_STICKER, "effects": schema.DEFAULT_EFFECT, "fx": schema.DEFAULT_FX},
    }


@app.get("/api/fonts/{name}")
def font_file(name: str):
    files = {f for pair in FONTS.values() for f in pair if f}
    if name not in files:
        raise HTTPException(404)
    return FileResponse(FONTS_DIR / name, media_type="font/ttf", headers={"Cache-Control": "max-age=86400"})


# ------------------------------------------------------------------ projects

@app.get("/api/projects")
def projects():
    return storage.list_projects()


@app.post("/api/projects")
def create_project(body: dict = Body(default={})):
    return storage.create_project(body.get("name") or "Untitled reel", body.get("aspect") or "9:16")


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    p = _project_or_404(pid)
    return {"project": p, "assets": storage.load_assets(pid)}


@app.put("/api/projects/{pid}")
def save_project(pid: str, project: dict = Body(...)):
    _project_or_404(pid)
    project["id"] = pid
    return storage.save_project(project)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    storage.delete_project(pid)
    return {"ok": True}


# ------------------------------------------------------------------ media

@app.post("/api/projects/{pid}/media")
def upload(pid: str, file: UploadFile = File(...)):
    _project_or_404(pid)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in VIDEO_EXT | AUDIO_EXT | IMAGE_EXT:
        raise HTTPException(400, f"Unsupported file type {ext or '(none)'}")
    aid = uid("m_")
    path = save_upload(pid, aid, file.filename or f"upload{ext}", file.file)
    storage.update_asset(pid, aid, id=aid, name=file.filename, path=str(path), status="queued", ready=False,
                         added=time.time())
    job = jobs.submit("ingest", ingest, pid, aid, str(path), project=pid, label=f"Importing {file.filename}")
    return {"asset": storage.load_assets(pid)[aid], "job": job.to_dict()}


@app.post("/api/start/settings")
def start_settings(body: dict = Body(...)):
    """What the one START box will do with this text: style, language, format, script or instruction."""
    from .assistant.auto_reel import infer_settings
    return infer_settings(str(body.get("text") or ""))


@app.post("/api/voice-prompt")
def voice_prompt(file: UploadFile = File(...)):
    """Speak your instruction instead of typing it: returns the words (in English)."""
    import tempfile
    from .captions.transcribe import voice_prompt as vp
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / ("prompt" + (Path(file.filename or "").suffix or ".webm"))
        with open(path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        try:
            return vp(str(path))
        except Exception as e:
            raise HTTPException(400, f"Could not hear that recording: {str(e)[-200:]}")


@app.get("/api/sfx/{name}.ogg")
def sfx_preview(name: str):
    from .audio.sfx_library import DIR, SFX
    if name not in SFX or not (DIR / f"{name}.ogg").is_file():
        raise HTTPException(404, "No such sound")
    return FileResponse(DIR / f"{name}.ogg", media_type="audio/ogg")


@app.post("/api/projects/{pid}/sfx")
def sfx_add(pid: str, body: dict = Body(...)):
    """Import a bundled sound effect into the project (once) and return its asset."""
    from .audio.sfx_library import ensure_asset
    _project_or_404(pid)
    try:
        return {"asset": ensure_asset(pid, str(body.get("name") or ""))}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{pid}/assets")
def assets(pid: str):
    _project_or_404(pid)
    return storage.load_assets(pid)


@app.delete("/api/projects/{pid}/media/{aid}")
def delete_asset(pid: str, aid: str):
    storage.remove_asset(pid, aid)
    return {"ok": True}


ALLOWED_MEDIA = {"proxy.mp4", "proxy.m4a", "proxy.jpg", "thumb.jpg", "thumbs.jpg", "thumbs.json", "waveform.json"}


@app.get("/api/projects/{pid}/media/{aid}/contact.jpg")
def contact_sheet(pid: str, aid: str):
    """Source contact sheet: 12 frames with timestamps (framing and light at a glance)."""
    from .render.sheets import source_sheet
    a = storage.load_assets(pid).get(aid)
    if not a or a.get("kind") != "video" or a.get("status") != "ready":
        raise HTTPException(404)
    p = storage.media_dir(pid, aid) / "contact.jpg"
    if not p.is_file():
        p.write_bytes(source_sheet(a["path"], float(a.get("duration") or 1)))
    return FileResponse(p, media_type="image/jpeg")


@app.get("/api/projects/{pid}/media/{aid}/{name}")
def media_file(pid: str, aid: str, name: str):
    if name not in ALLOWED_MEDIA:
        raise HTTPException(404)
    p = storage.project_dir(pid) / "media" / aid / name
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=3600"})


@app.get("/api/projects/{pid}/derived/{name}")
def derived_file(pid: str, name: str):
    if not name.endswith("_proxy.mp4") or "/" in name or ".." in name:
        raise HTTPException(404)
    p = storage.cache_dir(pid) / "derived" / name
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


@app.post("/api/projects/{pid}/media/{aid}/analyze")
def analyze(pid: str, aid: str):
    a = storage.load_assets(pid).get(aid)
    if not a:
        raise HTTPException(404)

    def work(job):
        res = analyze_asset(job, a["path"], float(a.get("duration") or 1))
        storage.update_asset(pid, aid, analysis=res)
        return res
    return jobs.submit("analyze", work, project=pid, label=f"Analysing {a.get('name')}").to_dict()


# ------------------------------------------------------------------ jobs

@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404)
    return j.to_dict()


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str):
    return {"ok": jobs.cancel(job_id)}


@app.get("/api/projects/{pid}/jobs")
def project_jobs(pid: str):
    return jobs.list_jobs(pid)


# ------------------------------------------------------------------ edits / assistant

@app.post("/api/projects/{pid}/ops")
def ops(pid: str, body: dict = Body(...)):
    p = _full(pid, body.get("project"))
    oplist = body.get("ops") or []
    label = body.get("label") or ", ".join(o.get("op", "?") for o in oplist)
    return jobs.submit("ops", run_ops, pid, p, oplist, project=pid, label=label).to_dict()


@app.post("/api/projects/{pid}/assistant/plan")
def assistant_plan(pid: str, body: dict = Body(...)):
    p = _full(pid, body.get("project"))
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        raise HTTPException(400, "Type an instruction")
    use = body.get("useClaude")
    return planner.plan(instruction, p, use_claude=use)


@app.post("/api/projects/{pid}/bake")
def bake(pid: str, body: dict = Body(...)):
    from .vision.bake import ensure_derived
    p = _full(pid, body.get("project"))
    return jobs.submit("bake", lambda job: {"baked": ensure_derived(job, pid, p, storage.cache_dir(pid), (0, 1))},
                       project=pid, label="Processing clips (stabilise / background)").to_dict()


@app.post("/api/projects/{pid}/derived-status")
def derived_status(pid: str, body: dict = Body(...)):
    """For clips that need processing (stabilise / background), whether it is done."""
    from .render.graph import derived_key
    p = _full(pid, body.get("project"))
    d = storage.cache_dir(pid) / "derived"
    out = {}
    for track in ("main", "overlay"):
        for c in p["tracks"][track]["clips"]:
            key = derived_key(c)
            if key:
                out[c["id"]] = {"key": key, "ready": (d / f"{key}.mp4").is_file(),
                                "proxy": f"/api/projects/{pid}/derived/{key}_proxy.mp4"
                                if (d / f"{key}_proxy.mp4").is_file() else None}
    return out


# ------------------------------------------------------------------ render

@app.post("/api/projects/{pid}/frame")
def frame(pid: str, body: dict = Body(...)):
    p = _full(pid, body.get("project"))
    try:
        jpg = exporter.render_frame(pid, p, float(body.get("t") or 0), int(body.get("width") or 540))
    except (ffutil.FFmpegError, ValueError) as e:
        return JSONResponse({"error": str(e)[-1500:]}, status_code=422)
    return Response(jpg, media_type="image/jpeg")


@app.post("/api/projects/{pid}/preview")
def preview(pid: str, body: dict = Body(...)):
    p = _full(pid, body.get("project"))
    t0, t1 = float(body.get("t0") or 0), float(body.get("t1") or 10)
    return jobs.submit("preview", exporter.render_preview, pid, p, t0, t1, project=pid,
                       label="Preview render").to_dict()


@app.post("/api/projects/{pid}/animations")
def make_animation(pid: str, body: dict = Body(...)):
    """Render one of the template animations and import it as a media clip."""
    from .anims import render as anims
    _project_or_404(pid)
    kind, raw = body.get("kind"), body.get("spec") or {}
    try:
        anims.validate(kind, raw)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    ok, why = anims.available()
    if not ok:
        raise HTTPException(503, why)

    def work(job):
        mp4, spec = anims.render(kind, raw, storage.cache_dir(pid), job)
        aid = uid("m_")
        d = storage.media_dir(pid, aid)
        dst = d / "source.mp4"
        shutil.copy(mp4, dst)
        name = f"{anims.ANIMATIONS[kind]['label']}.mp4"
        storage.update_asset(pid, aid, id=aid, name=name, path=str(dst), status="queued", ready=False,
                             added=time.time(), animation={"kind": kind, "spec": spec})
        job.update(0.9, "Importing the clip")
        return ingest(job, pid, aid, str(dst))

    return jobs.submit("animation", work, project=pid, label=f"Animation: {anims.ANIMATIONS[kind]['label']}").to_dict()


@app.post("/api/projects/{pid}/review")
def review(pid: str, body: dict = Body(...)):
    """Exact stills at every scene change and caption, as one contact sheet."""
    from .render.sheets import review_sheet
    p = _full(pid, body.get("project"))
    return jobs.submit("review", review_sheet, pid, p, storage.cache_dir(pid), project=pid,
                       label="Review stills").to_dict()


@app.get("/api/projects/{pid}/review.jpg")
def review_file(pid: str):
    p = storage.cache_dir(pid) / "review.jpg"
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/projects/{pid}/sql/run")
def sql_run(pid: str, body: dict = Body(...)):
    """Try the query on the example tables (SQLite) without changing the project."""
    from .assistant.sql_reel import parse_table, run_query
    try:
        tables = [parse_table(t.get("name", f"table{i + 1}"), t.get("csv", "")) for i, t in enumerate(body.get("tables") or [])]
    except (ValueError, IndexError) as e:
        raise HTTPException(400, str(e))
    return {"tables": tables, "result": run_query(tables, body.get("query") or "")}


@app.get("/api/projects/{pid}/preview.mp4")
def preview_file(pid: str):
    p = storage.cache_dir(pid) / "preview.mp4"
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-store"})


@app.post("/api/projects/{pid}/export")
def export(pid: str, body: dict = Body(...)):
    p = _full(pid, body.get("project"))
    opts = body.get("options") or {}
    try:
        exporter.resolve_options(p, opts)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return jobs.submit("export", exporter.export, pid, p, opts, project=pid, label="Export").to_dict()


@app.get("/api/projects/{pid}/exports")
def exports(pid: str):
    d = storage.exports_dir(pid)
    return [{"file": f.name, "url": f"/api/projects/{pid}/exports/{f.name}", "size": f.stat().st_size,
             "created": f.stat().st_mtime} for f in sorted(d.glob("*.mp4"), key=lambda f: -f.stat().st_mtime)]


@app.get("/api/projects/{pid}/exports/{name}")
def export_file(pid: str, name: str, download: int = 0):
    p = storage.exports_dir(pid) / name
    if "/" in name or ".." in name or not p.is_file():
        raise HTTPException(404)
    media = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "video/mp4"
    return FileResponse(p, filename=name if download else None, media_type=media)


# ------------------------------------------------------------------ frontend

if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        f = FRONTEND_DIST / path
        if path and f.is_file() and FRONTEND_DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(FRONTEND_DIST / "index.html")
