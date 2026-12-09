"""Import: probe the file, then build a light proxy, a thumbnail strip and waveform peaks.

The proxy (H.264, long side <= 1280, keyframe every 0.5 s) is only for smooth scrubbing in
the browser. Exports always read the original file, so quality is never reduced.
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np

from .. import ffutil, storage

PEAKS_PER_SEC = 50
THUMB_H = 96
THUMB_COUNT_MAX = 48

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".3gp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def save_upload(pid: str, aid: str, filename: str, fileobj) -> Path:
    ext = Path(filename).suffix.lower() or ".bin"
    dst = storage.media_dir(pid, aid) / f"source{ext}"
    with open(dst, "wb") as out:
        shutil.copyfileobj(fileobj, out, length=4 * 1024 * 1024)
    return dst


def ingest(job, pid: str, aid: str, src: str) -> dict:
    try:
        return _ingest(job, pid, aid, src)
    except Exception as e:
        storage.update_asset(pid, aid, status="error", ready=False, error=str(e)[-400:])
        raise


def _ingest(job, pid: str, aid: str, src: str) -> dict:
    src_path = Path(src)
    d = storage.media_dir(pid, aid)
    job.update(0.02, "Reading file")
    info = ffutil.probe(src_path)
    kind = info["kind"]
    if kind == "unknown":
        raise ValueError("Unsupported file: no audio or video stream found")
    storage.update_asset(pid, aid, **info, status="processing")

    if kind == "image":
        thumb = d / "thumb.jpg"
        ffutil.run(["-i", str(src_path), "-vf", "scale='min(640,iw)':-2", "-q:v", "3", str(thumb)])
        shutil.copy(thumb, d / "proxy.jpg")
        return storage.update_asset(pid, aid, status="ready", ready=True, proxy="proxy.jpg")

    dur = info["duration"]
    if kind == "video":
        job.update(0.05, "Building preview proxy")
        w, h = info["width"], info["height"]
        long_side = max(w, h)
        scale = "scale=-2:-2"
        if long_side > 1280:
            scale = "scale=1280:-2" if w >= h else "scale=-2:1280"
        args = ["-i", str(src_path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"{scale},format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-g", "15", "-keyint_min", "15",
                "-sc_threshold", "0", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart",
                str(d / "proxy.mp4")]
        ffutil.run(args, duration=dur, on_progress=lambda p: job.update(0.05 + 0.7 * p))
        proxy = "proxy.mp4"
        job.update(0.78, "Thumbnails")
        _thumbs(src_path, d, dur, info)
    else:
        job.update(0.1, "Preparing audio")
        ffutil.run(["-i", str(src_path), "-vn", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                    str(d / "proxy.m4a")], duration=dur, on_progress=lambda p: job.update(0.1 + 0.6 * p))
        proxy = "proxy.m4a"

    peaks = None
    if info.get("hasAudio"):
        job.update(0.9, "Waveform")
        peaks = waveform_peaks(src_path)
        (d / "waveform.json").write_text(json.dumps({"rate": PEAKS_PER_SEC, "peaks": peaks}))
    return storage.update_asset(pid, aid, status="ready", ready=True, proxy=proxy,
                                waveform=peaks is not None,
                                thumbs=(d / "thumbs.jpg").is_file())


def _thumbs(src: Path, d: Path, dur: float, info: dict) -> None:
    count = max(1, min(THUMB_COUNT_MAX, int(math.ceil(dur / 1.0))))
    tw = int(round(THUMB_H * info["width"] / max(1, info["height"]) / 2) * 2)
    rate = count / max(dur, 0.04)
    ffutil.run(["-i", str(src), "-vf", f"fps={rate:.6f},scale={tw}:{THUMB_H},tile={count}x1",
                "-frames:v", "1", "-q:v", "4", str(d / "thumbs.jpg")])
    ffutil.run(["-ss", f"{min(1.0, dur / 3):.2f}", "-i", str(src), "-frames:v", "1",
                "-vf", "scale=-2:360", "-q:v", "3", str(d / "thumb.jpg")])
    meta = {"count": count, "w": tw, "h": THUMB_H, "interval": dur / count}
    (d / "thumbs.json").write_text(json.dumps(meta))


def waveform_peaks(src: Path, rate: int = PEAKS_PER_SEC) -> list[int]:
    sr = 8000
    a = ffutil.decode_audio(src, sr=sr)
    hop = sr // rate
    n = len(a) // hop
    if n == 0:
        return []
    m = np.abs(a[: n * hop]).reshape(n, hop).max(axis=1)
    return np.clip(np.round(np.sqrt(np.clip(m, 0, 1)) * 255), 0, 255).astype(int).tolist()
