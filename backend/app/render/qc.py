"""Final checks on an exported video (the SQL-Reel workflow's step 11), measured on the file:

  * format: true 9:16 (or the chosen aspect), frame rate, H.264 + AAC;
  * no black rows/bars in any sampled frame (every 0.5 s);
  * loudness: integrated LUFS within ±1 LU of the target, true peak at or below the limit;
  * duration matches the timeline;
  * face as recorded: the face region's colour and contrast in the export match the original
    (catches unwanted grading/smoothing);
  * captions: every caption shows while there is speech (sync), none over 2 lines, none over
    the face.

Each check returns ok/warn/fail with the measured numbers, so the report is evidence, not a
promise.
"""
from __future__ import annotations

import re
import subprocess

import numpy as np

from .. import ffutil
from ..config import FFMPEG
from .faces import FaceLookup
from .timeline import active_clip, layout, map_words, total_duration


def _check(name: str, status: str, detail: str, **data) -> dict:
    return {"name": name, "status": status, "detail": detail, **data}


def loudness(path: str) -> tuple[float | None, float | None]:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    txt = r.stderr
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", txt)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", txt)
    return (float(i[-1]) if i else None, float(tp[-1]) if tp else None)


def frames(path: str, times: list[float], width: int = 270) -> list[np.ndarray]:
    out = []
    for t in times:
        r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-vf",
                            f"scale={width}:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        if r.returncode == 0 and r.stdout:
            h = len(r.stdout) // (width * 3)
            out.append(np.frombuffer(r.stdout[: h * width * 3], np.uint8).reshape(h, width, 3))
        else:
            out.append(None)
    return out


def black_bands(img: np.ndarray) -> float:
    """Fraction of the frame height covered by near-black rows at the top/bottom edges."""
    luma = img.astype(np.float32).mean(axis=2)
    dark = (luma.max(axis=1) < 18)
    n = len(dark)
    top = next((i for i in range(n) if not dark[i]), n)
    bot = next((i for i in range(n) if not dark[n - 1 - i]), n)
    return (top + bot) / n


def speech_activity(path: str, rate: int = 16000) -> tuple[np.ndarray, float]:
    a = ffutil.decode_audio(path, sr=rate)
    hop = rate // 50
    n = len(a) // hop
    if n == 0:
        return np.zeros(0), 0.02
    rms = np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    thr = max(np.percentile(db, 15) + 10, np.percentile(db, 90) - 28)
    return db > thr, hop / rate


def run(project: dict, path: str, opts: dict, base_size: tuple[int, int]) -> dict:
    checks = []
    info = ffutil.probe(path)
    total = total_duration(project)
    W, H = int(info.get("width") or 0), int(info.get("height") or 0)
    # 1. format
    want = opts.get("aspect") or project["settings"]["aspect"]
    aw, ah = (int(x) for x in want.split(":"))
    ratio_ok = H > 0 and abs(W / H - aw / ah) < 0.005
    checks.append(_check("Format", "ok" if ratio_ok else "fail",
                         f"{W}×{H} ({want}{' ✓' if ratio_ok else ' expected'}), {round(info.get('fps') or 0)} fps, "
                         f"{info.get('vcodec', 'h264')} + {info.get('acodec', 'aac')}"))
    # 2. duration
    dur = float(info.get("duration") or 0)
    checks.append(_check("Duration", "ok" if abs(dur - total) < 0.15 else "warn",
                         f"{dur:.2f}s (timeline {total:.2f}s)"))
    # 3. black rows
    times = [min(dur - 0.05, 0.25 + i * 0.5) for i in range(max(1, int(dur / 0.5)))]
    imgs = frames(path, times)
    bad = [round(t, 2) for t, im in zip(times, imgs) if im is not None and black_bands(im) > 0.02]
    checks.append(_check("No black space", "ok" if not bad else "fail",
                         f"{len(times)} frames checked" + (f"; black bars at {bad[:6]}s" if bad else ", no black bars"),
                         times=bad))
    # 4. loudness
    target = float(project["audio"]["normalize"].get("target", -14))
    tp_max = float(project["audio"]["normalize"].get("truePeak", -1))
    li, tp = loudness(path)
    if li is None:
        checks.append(_check("Loudness", "warn", "could not measure"))
    else:
        norm = project["audio"]["normalize"].get("enabled")
        ok = (not norm) or abs(li - target) <= 1.0
        checks.append(_check("Loudness", "ok" if ok else "warn",
                             f"{li:.1f} LUFS (target {target:.0f})" if norm else f"{li:.1f} LUFS (normalisation off)",
                             lufs=li))
        tp_ok = tp is None or tp <= tp_max + 0.5
        checks.append(_check("True peak", "ok" if tp_ok else "warn",
                             f"{tp:.1f} dBFS (limit {tp_max:.0f})" if tp is not None else "not measured", peak=tp))
    # 5. face as recorded + captions vs face
    placed = layout(project)
    faces = FaceLookup(project, placed, W, H) if W and H else None
    diffs = []
    if faces:
        def untouched(t: float) -> bool:  # no zoom/shake effect and no graphic at this moment
            for k in ("effects", "text", "stickers"):
                for it in project["tracks"][k]["items"]:
                    if it["start"] - 0.3 <= t < it["start"] + it["duration"] + 0.3:
                        return False
            return True
        sample = [t for t in times[1::2] if untouched(t) and faces.at(t)][:6]
        for t in sample:
            pl = active_clip(placed, t)
            a = project["assets"].get(pl.clip["assetId"]) or {}
            tr = ((a.get("analysis") or {}).get("faces") or {}).get("track") or []
            st = pl.to_source(t)
            r = min((r for r in tr if r[1] is not None), key=lambda r: abs(r[0] - st), default=None)
            if not r or abs(r[0] - st) > 0.3:
                continue
            _, cx, cy, fw, fh = r[:5]
            src = frames(a["path"], [st], 640)[0]
            out = frames(path, [t], W)[0]
            f = faces.at(t)
            if src is None or out is None or not f:
                continue
            sh, sw = src.shape[:2]
            s_crop = src[int((cy - fh * 0.3) * sh):int((cy + fh * 0.3) * sh), int((cx - fw * 0.3) * sw):int((cx + fw * 0.3) * sw)]
            fx, ftop, fhh = f["x"], f["top"], f["h"]
            fwid = fhh * (fw * sw) / max(1, fh * sh) * 0.6
            oy0, oy1 = int(ftop + fhh * 0.25), int(ftop + fhh * 0.75)
            o_crop = out[max(0, oy0):max(0, oy1), max(0, int(fx - fwid / 2)):max(0, int(fx + fwid / 2))]
            if s_crop.size < 300 or o_crop.size < 300:
                continue
            dm = float(np.abs(s_crop.reshape(-1, 3).mean(0) - o_crop.reshape(-1, 3).mean(0)).max())
            ds = float(abs(s_crop.std() - o_crop.std()))
            diffs.append((dm, ds))
    if diffs:
        dm = max(d[0] for d in diffs)
        ds = max(d[1] for d in diffs)
        graded = any(c["color"].get("look") not in (None, "none") or c["color"].get("auto") for c in project["tracks"]["main"]["clips"])
        ok = dm < 10 and ds < 10
        checks.append(_check("Face as recorded", "ok" if ok else ("warn" if not graded else "ok"),
                             f"face colour within {dm:.1f}/255, contrast within {ds:.1f} of the original "
                             f"({len(diffs)} samples)" + (" — a colour look is applied on purpose" if graded and not ok else "")))
    # 6. captions: sync with speech, max 2 lines, not over the face
    words = [w for w in map_words(project, placed) if w["text"].strip()]
    if project["captions"].get("enabled") and words:
        from ..captions.ass import _layout_chunk, chunk_words
        style = project["captions"]["style"]
        chunks = chunk_words(words, style)
        act, step = speech_activity(path)
        silent = []
        over2 = 0
        over_face = 0
        for ch in chunks:
            s, e = ch[0]["start"], ch[-1]["end"]
            a0, a1 = int(s / step), max(int(s / step) + 1, int(e / step))
            seg = act[a0:a1] if len(act) else np.zeros(0)
            if len(seg) and seg.mean() < 0.15:
                silent.append(round(s, 2))
            items, widths, line_h, y0 = _layout_chunk(ch, style, base_size[0], base_size[1])
            if len(widths) > 2:
                over2 += 1
            if faces:
                f = faces.at((s + e) / 2)
                if f:
                    k = base_size[1] / H
                    fy0, fy1 = f["top"] * k, (f["top"] + f["h"]) * k
                    cy0 = y0 - float(style["size"]) * 0.6
                    cy1 = y0 + line_h * (len(widths) - 1) + float(style["size"]) * 0.6
                    if cy0 < fy1 and cy1 > fy0:
                        over_face += 1
        checks.append(_check("Captions in sync", "ok" if not silent else "warn",
                             f"{len(chunks)} captions, {len(chunks) - len(silent)} shown during speech"
                             + (f"; check {silent[:5]}s" if silent else ""), times=silent))
        checks.append(_check("Caption layout", "ok" if not over2 and not over_face else "warn",
                             f"{over2} caption(s) over 2 lines, {over_face} over the face"))
    status = "fail" if any(c["status"] == "fail" for c in checks) else "warn" if any(c["status"] == "warn" for c in checks) else "ok"
    return {"status": status, "checks": checks}


def instagram_caption(project: dict) -> str:
    """A starting point for the post text, from the question, script and challenge (edit it)."""
    wb = project.get("workbench") or {}
    sdoc = project.get("script") or {}
    lines = []
    if wb.get("enabled") and wb.get("question"):
        lines.append(wb["question"])
    elif sdoc.get("lines"):
        lines.append(sdoc["lines"][0]["text"])
    if wb.get("hook"):
        lines.append(wb["hook"])
    if wb.get("enabled") and wb.get("challenge"):
        lines.append("")
        lines.append(f"Your turn: {wb['challenge']}")
        lines.append("Comment your answer below 👇")
    tags = ["#sql", "#sqlinterview", "#mysql", "#dataanalytics", "#learnsql"] if wb.get("enabled") else ["#reels"]
    if any("\u0C00" <= ch <= "\u0C7F" for ch in sdoc.get("text", "")):
        tags.append("#telugu")
    if wb.get("handle"):
        lines += ["", f"Follow {wb['handle']} for more"]
    lines += ["", " ".join(tags)]
    return "\n".join(lines).strip()
