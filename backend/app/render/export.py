"""Export, preview frames and preview renders."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .. import ffutil, storage
from ..config import hw_encoders
from ..schema import ASPECTS
from .graph import compile_project
from .timeline import slice_project, total_duration

PRESETS = {
    "reel": {"label": "Instagram Reel (1080×1920)", "aspect": "9:16", "height": 1920, "fps": 30},
    "shorts": {"label": "YouTube Shorts (1080×1920, 60fps)", "aspect": "9:16", "height": 1920, "fps": 60},
    "youtube": {"label": "YouTube landscape (1920×1080)", "aspect": "16:9", "height": 1080, "fps": 30},
    "square": {"label": "Square post (1080×1080)", "aspect": "1:1", "height": 1080, "fps": 30},
    "custom": {"label": "Custom"},
}
RESOLUTIONS = {"720p": 720, "1080p": 1080, "4k": 2160}  # short side
QUALITY = {"draft": 26, "high": 18, "max": 15}


def output_size(aspect: str, resolution: str) -> tuple[int, int]:
    bw, bh = ASPECTS.get(aspect, ASPECTS["9:16"])
    short = RESOLUTIONS.get(resolution, 1080)
    k = short / min(bw, bh)
    return int(round(bw * k / 2) * 2), int(round(bh * k / 2) * 2)


def max_source_short_side(project: dict) -> int:
    used = {c["assetId"] for c in project["tracks"]["main"]["clips"]} | \
           {c["assetId"] for c in project["tracks"]["overlay"]["clips"]}
    sides = [min(a.get("width") or 0, a.get("height") or 0) for k, a in project.get("assets", {}).items()
             if k in used and a.get("kind") in ("video", "image")]
    return max(sides) if sides else 0


def resolve_options(project: dict, opts: dict) -> dict:
    preset = PRESETS.get(opts.get("preset") or "custom", PRESETS["custom"])
    aspect = preset.get("aspect") or opts.get("aspect") or project["settings"]["aspect"]
    res = opts.get("resolution") or "1080p"
    if res == "4k" and max_source_short_side(project) < 1440:
        raise ValueError("4K export needs 4K (or at least 1440p) source footage; your clips are lower "
                         "resolution, so 4K would only upscale. Choose 1080p.")
    fps = int(opts.get("fps") or preset.get("fps") or project["settings"]["fps"] or 30)
    fps = 60 if fps >= 50 else 30
    W, H = output_size(aspect, res)
    return {"aspect": aspect, "W": W, "H": H, "fps": fps, "quality": opts.get("quality") or "high",
            "encoder": opts.get("encoder") or "auto", "audioBitrate": opts.get("audioBitrate") or "320k",
            "resolution": res}


def _project_for_aspect(project: dict, aspect: str) -> dict:
    if aspect == project["settings"]["aspect"]:
        return project
    p = json.loads(json.dumps(project))
    p["settings"]["aspect"] = aspect
    return p


def video_codec_args(quality: str, encoder: str, fps: int) -> tuple[list[str], str]:
    hw = hw_encoders()
    crf = QUALITY.get(quality, 18)
    gop = str(fps * 2)
    if encoder in ("auto", "nvenc") and hw.get("h264_nvenc"):
        return (["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", str(crf + 1),
                 "-b:v", "0", "-profile:v", "high", "-g", gop, "-bf", "3"], "h264_nvenc (GPU)")
    if encoder in ("auto", "qsv") and hw.get("h264_qsv"):
        return (["-c:v", "h264_qsv", "-global_quality", str(crf + 2), "-preset", "slower", "-g", gop], "h264_qsv (GPU)")
    if encoder in ("auto", "videotoolbox") and hw.get("h264_videotoolbox"):
        return (["-c:v", "h264_videotoolbox", "-q:v", str(max(40, 90 - crf * 2)), "-g", gop], "videotoolbox (GPU)")
    preset = {"draft": "veryfast", "high": "medium", "max": "slow"}.get(quality, "medium")
    return (["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high", "-level", "5.1",
             "-g", gop, "-bf", "3"], "libx264 (CPU)")


def measure_loudness(project: dict, W: int, H: int, fps: int, cache: Path, base, job=None) -> dict | None:
    if not project["audio"]["normalize"].get("enabled"):
        return None
    g = compile_project(project, W, H, fps, cache, base_size=base, want_video=False, measure_loudness=True)
    args = g.args() + ["-map", f"[{g.aout}]", "-f", "null", "-"]
    err = ffutil.run(args, duration=g.duration,
                     on_progress=(lambda p: job.update(0.02 + 0.13 * p, "Measuring loudness")) if job else None)
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", err, re.S)
    if not m:
        return None
    data = json.loads(m[-1])
    if data.get("input_i") in ("-inf", None) or float(data["input_i"]) < -70:
        return None  # silent: nothing to normalise
    return data


def export(job, pid: str, project: dict, opts: dict) -> dict:
    from ..vision.bake import ensure_derived
    o = resolve_options(project, opts)
    project = _project_for_aspect(project, o["aspect"])
    cache = storage.cache_dir(pid)
    job.update(0.01, "Preparing")
    ensure_derived(job, pid, project, cache, (0.0, 0.0))
    base = ASPECTS[o["aspect"]]
    total = total_duration(project)
    if total <= 0:
        raise ValueError("The timeline is empty: add a clip first")
    from . import fxbake
    if fxbake.segments(project):
        job.update(0.02, "Effects")
        fxbake.ensure(project, o["W"], o["H"], o["fps"], cache, base, job, 0.02, 0.1)
    wbs = project.get("workbench") or {}
    if wbs.get("enabled") and o["H"] > o["W"]:
        from . import workbench
        job.update(0.02, "Drawing the Workbench screen")
        workbench.bake(project, o["W"], o["H"], o["fps"], cache, 0.0, total, job, 0.02, 0.1)
    ln = measure_loudness(project, o["W"], o["H"], o["fps"], cache, base, job)
    g = compile_project(project, o["W"], o["H"], o["fps"], cache, base_size=base, loudnorm=ln)
    vargs, enc_label = video_codec_args(o["quality"], o["encoder"], o["fps"])
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", project.get("name") or "export").strip("_") or "export"
    fname = f"{name}_{o['W']}x{o['H']}_{o['fps']}fps_{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    out = storage.exports_dir(pid) / fname
    args = g.args() + ["-map", f"[{g.vout}]", "-map", f"[{g.aout}]", *vargs, "-pix_fmt", "yuv420p",
                       "-r", str(o["fps"]), "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                       "-c:a", "aac", "-b:a", o["audioBitrate"], "-ar", "48000", "-movflags", "+faststart",
                       "-t", f"{total:.3f}", str(out)]
    job.update(0.16, f"Rendering with {enc_label}")
    try:
        ffutil.run(args, duration=total, on_progress=lambda p: job.update(0.16 + 0.83 * p))
    except ffutil.FFmpegError:
        if "GPU" in enc_label:  # hardware encoder failed mid-way: fall back to CPU
            vargs, enc_label = video_codec_args(o["quality"], "cpu", o["fps"])
            args = g.args() + ["-map", f"[{g.vout}]", "-map", f"[{g.aout}]", *vargs, "-pix_fmt", "yuv420p",
                               "-r", str(o["fps"]), "-c:a", "aac", "-b:a", o["audioBitrate"], "-ar", "48000",
                               "-movflags", "+faststart", "-t", f"{total:.3f}", str(out)]
            ffutil.run(args, duration=total, on_progress=lambda p: job.update(0.16 + 0.83 * p))
        else:
            raise
    # cover: frame 0 (the question card on SQL Reels) as a JPG, embedded as the MP4's cover art
    cover_name = None
    if opts.get("cover", True):
        job.update(0.99, "Cover image")
        cover_name = out.stem + "_cover.jpg"
        cover = out.with_name(cover_name)
        cover.write_bytes(render_frame(pid, project, 0.0, o["W"]))
        tmp = out.with_name(out.stem + ".cover.mp4")
        ffutil.run(["-i", str(out), "-i", str(cover), "-map", "0", "-map", "1", "-c", "copy",
                    "-disposition:v:1", "attached_pic", "-movflags", "+faststart", str(tmp)])
        tmp.replace(out)
    report = None
    if opts.get("qc", True):
        job.update(0.995, "Final checks")
        from . import qc
        report = qc.run(project, str(out), o, base)
    from .qc import instagram_caption
    info = ffutil.probe(out)
    return {"file": fname, "url": f"/api/projects/{pid}/exports/{fname}", "width": info.get("width"),
            "height": info.get("height"), "fps": info.get("fps"), "duration": info.get("duration"),
            "size": out.stat().st_size, "encoder": enc_label, "loudness": ln and float(ln["input_i"]),
            "cover": cover_name and f"/api/projects/{pid}/exports/{cover_name}", "qc": report,
            "caption": instagram_caption(project)}


def render_frame(pid: str, project: dict, t: float, width: int = 540) -> bytes:
    """Exact preview frame at timeline time t, rendered through the full export pipeline."""
    aspect = project["settings"]["aspect"]
    bw, bh = ASPECTS.get(aspect, ASPECTS["9:16"])
    W = int(round(width / 2) * 2)
    H = int(round(W * bh / bw / 2) * 2)
    fps = int(project["settings"]["fps"])
    total = total_duration(project)
    t = max(0.0, min(t, max(0.0, total - 1.0 / fps)))
    cache = storage.cache_dir(pid)
    sl = slice_project(project, t, t + 2.0 / fps)
    g = compile_project(sl, W, H, fps, cache, base_size=(bw, bh), want_audio=False)
    args = g.args() + ["-map", f"[{g.vout}]", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "mjpeg",
                       "-q:v", "3", "-"]
    import subprocess

    from ..config import FFMPEG
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-v", "error", *args], capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        raise ffutil.FFmpegError(r.stderr.decode(errors="ignore")[-3000:])
    return r.stdout


def render_preview(job, pid: str, project: dict, t0: float, t1: float) -> dict:
    """Low-res, fast render of a time range, through the exact pipeline (with audio)."""
    from ..vision.bake import ensure_derived
    aspect = project["settings"]["aspect"]
    bw, bh = ASPECTS[aspect]
    W, H = output_size(aspect, "720p")
    fps = 30
    cache = storage.cache_dir(pid)
    ensure_derived(job, pid, project, cache, (0.0, 0.3))
    total = total_duration(project)
    t1 = min(t1, total)
    sl = slice_project(project, t0, t1) if (t0 > 0 or t1 < total) else project
    g = compile_project(sl, W, H, fps, cache, base_size=(bw, bh))
    out = storage.cache_dir(pid) / "preview.mp4"
    dur = t1 - t0
    args = g.args() + ["-map", f"[{g.vout}]", "-map", f"[{g.aout}]", "-c:v", "libx264", "-preset", "ultrafast",
                       "-crf", "26", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags",
                       "+faststart", "-t", f"{dur:.3f}", str(out)]
    ffutil.run(args, duration=dur, on_progress=lambda p: job.update(0.3 + 0.7 * p, "Rendering preview"))
    return {"url": f"/api/projects/{pid}/preview.mp4?v={int(time.time())}", "t0": t0, "t1": t1}
