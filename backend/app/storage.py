"""On-disk storage.

data/projects/<pid>/project.json   edit document (written only by the editor's autosave / API)
data/projects/<pid>/assets.json    media library (written only by the server: ingest, analysis)
data/projects/<pid>/media/<aid>/   source file, proxy.mp4, thumbs.jpg, waveform.json
data/projects/<pid>/cache/         derived renders (stabilised, segmented), LUTs, ASS files
data/projects/<pid>/exports/       finished exports

Splitting the edit document from the media library means a long server job (e.g. a proxy
or transcription) never races with the editor saving its document.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path

from .config import PROJECTS_DIR
from .schema import new_project, normalize_project

_lock = threading.RLock()


def project_dir(pid: str) -> Path:
    if not pid or "/" in pid or ".." in pid:
        raise KeyError(pid)
    return PROJECTS_DIR / pid


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


def create_project(name: str, aspect: str) -> dict:
    p = new_project(name, aspect)
    d = project_dir(p["id"])
    for sub in ("media", "cache", "exports"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    with _lock:
        _write_json(d / "project.json", p)
        _write_json(d / "assets.json", {})
    return p


def list_projects() -> list[dict]:
    out = []
    for d in sorted(PROJECTS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        f = d / "project.json"
        if f.is_file():
            try:
                p = json.loads(f.read_text())
            except Exception:
                continue
            assets = load_assets(p["id"])
            thumb = next((f"/api/projects/{p['id']}/media/{a['id']}/thumb.jpg" for a in assets.values()
                          if a.get("kind") == "video" and a.get("ready")), None)
            out.append({"id": p["id"], "name": p.get("name"), "updated": p.get("updated"),
                        "aspect": p.get("settings", {}).get("aspect"),
                        "clips": len(p.get("tracks", {}).get("main", {}).get("clips", [])),
                        "thumb": thumb})
    return out


def load_project(pid: str) -> dict:
    f = project_dir(pid) / "project.json"
    if not f.is_file():
        raise KeyError(pid)
    with _lock:
        return normalize_project(json.loads(f.read_text()))


def save_project(p: dict) -> dict:
    p = normalize_project(p)
    p.pop("assets", None)
    p["updated"] = time.time()
    d = project_dir(p["id"])
    if not d.is_dir():
        raise KeyError(p["id"])
    with _lock:
        _write_json(d / "project.json", p)
    return p


def delete_project(pid: str) -> None:
    d = project_dir(pid)
    if d.is_dir():
        shutil.rmtree(d)


def load_assets(pid: str) -> dict:
    f = project_dir(pid) / "assets.json"
    with _lock:
        return json.loads(f.read_text()) if f.is_file() else {}


def update_asset(pid: str, aid: str, **fields) -> dict:
    with _lock:
        assets = load_assets(pid)
        a = assets.get(aid, {"id": aid})
        a.update(fields)
        assets[aid] = a
        _write_json(project_dir(pid) / "assets.json", assets)
        return a


def remove_asset(pid: str, aid: str) -> None:
    with _lock:
        assets = load_assets(pid)
        assets.pop(aid, None)
        _write_json(project_dir(pid) / "assets.json", assets)
    shutil.rmtree(project_dir(pid) / "media" / aid, ignore_errors=True)


def media_dir(pid: str, aid: str) -> Path:
    d = project_dir(pid) / "media" / aid
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_dir(pid: str) -> Path:
    d = project_dir(pid) / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def exports_dir(pid: str) -> Path:
    d = project_dir(pid) / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def full_project(pid: str) -> dict:
    """Edit document plus the media library, the shape the renderer consumes."""
    p = load_project(pid)
    p["assets"] = load_assets(pid)
    return p
