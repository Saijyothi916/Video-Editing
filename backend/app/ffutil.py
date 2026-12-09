"""FFmpeg/ffprobe helpers: run with progress, probe media, decode audio."""
from __future__ import annotations

import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Callable

import numpy as np

from .config import FFMPEG, FFPROBE


class FFmpegError(RuntimeError):
    pass


def run(args: list[str], duration: float | None = None,
        on_progress: Callable[[float], None] | None = None, timeout: float | None = None,
        cwd: str | Path | None = None) -> str:
    """Run ffmpeg. Progress (0..1) is parsed from `-progress pipe:1` when a duration is known."""
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-y"]
    if on_progress and duration:
        cmd += ["-progress", "pipe:1", "-nostats"]
    cmd += args
    if not (on_progress and duration):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        if r.returncode != 0:
            raise FFmpegError(_tail(r.stderr))
        return r.stderr
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd)
    err_lines: list[str] = []

    import threading

    def read_err():
        for line in proc.stderr:  # type: ignore[union-attr]
            err_lines.append(line)
            if len(err_lines) > 400:
                del err_lines[:200]

    t = threading.Thread(target=read_err, daemon=True)
    t.start()
    try:
        for line in proc.stdout:  # type: ignore[union-attr]
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    us = int(line.split("=", 1)[1])
                    on_progress(min(1.0, us / 1e6 / duration))
                except ValueError:
                    pass
    except BaseException:
        proc.kill()
        raise
    proc.wait()
    t.join(timeout=2)
    if proc.returncode != 0:
        raise FFmpegError(_tail("".join(err_lines)))
    return "".join(err_lines)


def _tail(s: str, n: int = 25) -> str:
    lines = [l for l in (s or "").strip().splitlines() if l.strip()]
    return "\n".join(lines[-n:])


def probe(path: str | Path) -> dict:
    r = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise FFmpegError(r.stderr.strip() or "ffprobe failed")
    info = json.loads(r.stdout)
    fmt = info.get("format", {})
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    out: dict = {"duration": float(fmt.get("duration") or 0), "format": fmt.get("format_name"),
                 "size": int(fmt.get("size") or 0), "bitrate": int(fmt.get("bit_rate") or 0)}
    if v:
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(round(float(sd["rotation"])))
        rot = int((v.get("tags") or {}).get("rotate", rot))
        if abs(rot) % 180 == 90:  # ffmpeg auto-rotates on decode, so report display size
            w, h = h, w
        fps = 30.0
        for key in ("avg_frame_rate", "r_frame_rate"):
            try:
                f = Fraction(v.get(key) or "0/1")
                if 1 <= float(f) <= 240:
                    fps = float(f)
                    break
            except (ZeroDivisionError, ValueError):
                pass
        is_image = fmt.get("format_name", "") in ("image2", "png_pipe", "jpeg_pipe", "webp_pipe") or \
            v.get("codec_name") in ("png", "mjpeg", "webp", "bmp") and float(fmt.get("duration") or 0) < 0.1
        out.update(width=w, height=h, fps=round(fps, 3), vcodec=v.get("codec_name"),
                   pix_fmt=v.get("pix_fmt"), rotation=rot, kind="image" if is_image else "video",
                   hdr=(v.get("color_transfer") in ("smpte2084", "arib-std-b67")))
        if not out["duration"] and v.get("duration"):
            out["duration"] = float(v["duration"])
    else:
        out["kind"] = "audio" if a else "unknown"
    out["hasAudio"] = a is not None
    if a:
        out.update(acodec=a.get("codec_name"), sampleRate=int(a.get("sample_rate") or 48000),
                   channels=int(a.get("channels") or 2))
    if out["kind"] == "image":
        out["duration"] = 0.0
    return out


def decode_audio(path: str | Path, sr: int = 16000, start: float | None = None,
                 end: float | None = None) -> np.ndarray:
    args = [FFMPEG, "-v", "error", "-nostdin"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(path)]
    if end is not None:
        args += ["-t", f"{max(0.0, end - (start or 0)):.3f}"]
    args += ["-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    r = subprocess.run(args, capture_output=True)
    if r.returncode != 0:
        raise FFmpegError(r.stderr.decode(errors="ignore")[-2000:])
    return np.frombuffer(r.stdout, np.float32).copy()


def esc_filter_path(p: str | Path) -> str:
    """Escape a path for use inside a filtergraph option value."""
    s = str(p).replace("\\", "/")
    return s.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,").replace("[", r"\[").replace("]", r"\]")


_num = re.compile(r"^-?\d+(\.\d+)?$")


def f(x: float, nd: int = 4) -> str:
    """Format a float compactly for filter strings."""
    s = f"{x:.{nd}f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"
