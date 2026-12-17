"""Contact sheets: a grid of source frames (to judge framing and light before editing) and
review stills of the edit at every scene change and caption (to check readability)."""
from __future__ import annotations

import io
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from ..config import FFMPEG
from .workbench import font


def _label(img: Image.Image, text: str) -> None:
    d = ImageDraw.Draw(img)
    f = font("Inter", 18, True)
    w = f.getlength(text) + 14
    d.rounded_rectangle([6, 6, 6 + w, 32], 6, fill=(0, 0, 0))
    d.text((13, 8), text, font=f, fill=(255, 255, 255))


def grid(images: list[tuple[Image.Image, str]], cols: int = 4, width: int = 270) -> bytes:
    cells = []
    for im, label in images:
        im = im.convert("RGB")
        im = im.resize((width, int(im.height * width / im.width)))
        _label(im, label)
        cells.append(im)
    h = max(c.height for c in cells)
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * width + (cols + 1) * 6, rows * h + (rows + 1) * 6), (20, 20, 24))
    for i, c in enumerate(cells):
        sheet.paste(c, (6 + (i % cols) * (width + 6), 6 + (i // cols) * (h + 6)))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def source_sheet(path: str, duration: float, n: int = 12) -> bytes:
    """Evenly spaced frames of a source clip with timestamps."""
    out = []
    for i in range(n):
        t = duration * (i + 0.5) / n
        r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", "scale=360:-2",
                            "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
        if r.returncode == 0 and r.stdout:
            out.append((Image.open(io.BytesIO(r.stdout)), f"{int(t // 60)}:{t % 60:04.1f}"))
    if not out:
        raise ValueError("Could not read frames from this clip")
    return grid(out, cols=4)


def review_times(project: dict, limit: int = 24) -> list[tuple[float, str]]:
    """Moments worth checking: every Workbench scene change and every caption."""
    from .timeline import map_words, total_duration
    from .workbench import resolve_events
    from ..captions.ass import chunk_words
    total = total_duration(project)
    pts: list[tuple[float, str]] = [(0.0, "cover")]
    wb = project.get("workbench") or {}
    if wb.get("enabled"):
        e = resolve_events(project)
        named = [("card_end", "tables"), ("type_end", "query"), ("execute", "result"), ("challenge", "challenge"),
                 ("outro", "outro")]
        for k, lab in named:
            if e.get(k) is not None:
                pts.append((e[k] + 0.9, lab))
        for h in e.get("highlights", []):
            pts.append((h["start"] + 0.4, h.get("text") or h.get("column") or "highlight"))
    if project["captions"].get("enabled"):
        words = [w for w in map_words(project) if w["text"].strip()]
        for ch in chunk_words(words, project["captions"]["style"]):
            pts.append(((ch[0]["start"] + ch[-1]["end"]) / 2, "caption"))
    pts = sorted({round(min(max(0.0, t), max(0.0, total - 0.05)), 2): lab for t, lab in pts}.items())
    if len(pts) > limit:  # keep an even spread
        step = len(pts) / limit
        pts = [pts[int(i * step)] for i in range(limit)]
    return pts


def review_sheet(job, pid: str, project: dict, cache: Path) -> dict:
    from .export import render_frame
    pts = review_times(project)
    ims = []
    for i, (t, lab) in enumerate(pts):
        job.update(i / max(1, len(pts)), f"Rendering still {i + 1}/{len(pts)}")
        ims.append((Image.open(io.BytesIO(render_frame(pid, project, t, 360))), f"{t:.1f}s {lab}"))
    out = cache / "review.jpg"
    out.write_bytes(grid(ims, cols=4))
    return {"url": f"/api/projects/{pid}/review.jpg", "count": len(ims)}
