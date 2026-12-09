"""Clip analysis with classical computer vision (OpenCV) and the YuNet face detector.

- colour: black/white points and grey-world white balance → `colorlevels` corrections,
  plus an exposure check that suggests a low-light lift.
- faces: a smoothed face track (position, size, eye-line roll) at 4 samples/s.
- tilt: how far the frame is rotated, from the speaker's eye line (median roll) or,
  without a face, from the dominant near-horizontal/vertical edges (Hough lines).
"""
from __future__ import annotations

import math
import subprocess

import cv2
import numpy as np

from ..config import FFMPEG, YUNET_MODEL


def sample_frames(path: str, duration: float, fps: float, width: int = 480, start: float = 0.0):
    """Decode frames at `fps` scaled to `width` (rgb24). Yields (t, frame)."""
    probe_h = None
    args = [FFMPEG, "-v", "error", "-nostdin"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", path, "-an", "-vf", f"fps={fps},scale={width}:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    import json

    from ..config import FFPROBE
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-show_entries", "stream_side_data=rotation", "-of", "json", path], capture_output=True, text=True)
    info = json.loads(r.stdout or "{}").get("streams", [{}])[0]
    w0, h0 = info.get("width", 16), info.get("height", 9)
    rot = 0
    for sd in info.get("side_data_list") or []:
        rot = int(sd.get("rotation", 0))
    if abs(rot) % 180 == 90:
        w0, h0 = h0, w0
    probe_h = int(round(width * h0 / w0 / 2) * 2)
    size = width * probe_h * 3
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    i = 0
    try:
        while True:
            buf = proc.stdout.read(size)  # type: ignore[union-attr]
            if len(buf) < size:
                break
            yield start + i / fps, np.frombuffer(buf, np.uint8).reshape(probe_h, width, 3)
            i += 1
    finally:
        proc.kill()
        proc.wait()


def analyze_color(path: str, duration: float) -> dict:
    n = 16
    fps = max(0.05, n / max(duration, 0.5))
    frames = [fr for _, fr in sample_frames(path, duration, fps, 320)][:n]
    if not frames:
        return {}
    px = np.concatenate([f.reshape(-1, 3) for f in frames]).astype(np.float32) / 255.0
    lo = np.percentile(px, 0.5, axis=0)
    hi = np.percentile(px, 99.5, axis=0)
    luma = px @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mean_l = float(luma.mean())
    mx, mn = px.max(1), px.min(1)
    sat = (mx - mn) / (mx + 1e-6)
    mid = (luma > 0.15) & (luma < 0.85) & (sat < 0.35)
    if mid.sum() > 500:
        means = px[mid].mean(0)
    else:
        means = px.mean(0)
    gray = float(means.mean())
    gains = np.clip(gray / np.maximum(means, 1e-3), 0.85, 1.2)
    gains = 1 + (gains - 1) * 0.6           # partial correction keeps the scene's mood
    gains = gains / gains.min()
    black = np.clip(lo * 0.85, 0, 0.08)      # do not crush: move only 85% of the way
    white = np.clip(hi + (1 - hi) * 0.15, 0.82, 1.0)
    white = np.clip(black + (white - black) / gains, 0.6, 1.0)
    low_light = float(np.clip((0.40 - mean_l) / 0.25 * 100, 0, 80))
    cast = float(np.max(np.abs(means / max(gray, 1e-3) - 1)))
    return {
        "auto": {"black": [round(float(x), 4) for x in black], "white": [round(float(x), 4) for x in white]},
        "stats": {"meanLuma": round(mean_l, 3), "lo": [round(float(x), 3) for x in lo],
                  "hi": [round(float(x), 3) for x in hi], "colourCast": round(cast, 3),
                  "contrast": round(float(np.percentile(luma, 95) - np.percentile(luma, 5)), 3)},
        "suggest": {"lowLight": round(low_light), "denoise": 25 if mean_l < 0.3 else 0},
    }


def _detector(w: int, h: int):
    return cv2.FaceDetectorYN.create(str(YUNET_MODEL), "", (w, h), 0.6, 0.3, 50)


def analyze_faces(path: str, duration: float, rate: float = 4.0, on_progress=None) -> dict:
    track = []
    det = None
    total = max(1, int(duration * rate))
    for i, (t, fr) in enumerate(sample_frames(path, duration, rate, 640)):
        h, w = fr.shape[:2]
        if det is None:
            det = _detector(w, h)
        _, faces = det.detect(cv2.cvtColor(fr, cv2.COLOR_RGB2BGR))
        if faces is not None and len(faces):
            r = max(faces, key=lambda r: r[2] * r[3] * r[-1])
            x, y, fw, fh = (float(v) for v in r[:4])
            rex, rey, lex, ley = (float(v) for v in r[4:8])
            roll = math.degrees(math.atan2(ley - rey, lex - rex))
            track.append([round(t, 3), (x + fw / 2) / w, (y + fh / 2) / h, fw / w, fh / h, round(roll, 2)])
        else:
            track.append([round(t, 3), None, None, None, None, None])
        if on_progress and i % 8 == 0:
            on_progress(min(1.0, i / total))
    # smooth + fill short gaps
    arr = np.array([[np.nan if v is None else v for v in r[1:]] for r in track], np.float64) if track else np.zeros((0, 5))
    found = int(np.sum(~np.isnan(arr[:, 0]))) if len(arr) else 0
    if found >= 2:
        idx = np.arange(len(arr))
        good = ~np.isnan(arr[:, 0])
        for k in range(arr.shape[1]):
            col = arr[:, k]
            filled = np.interp(idx, idx[good], col[good])
            # only fill gaps up to 1.5 s
            gap_ok = np.array([np.min(np.abs(idx[good] - i)) <= rate * 1.5 for i in idx])
            col = np.where(gap_ok, filled, np.nan)
            # light moving average
            valid = ~np.isnan(col)
            sm = col.copy()
            for i in range(len(col)):
                win = col[max(0, i - 2): i + 3]
                win = win[~np.isnan(win)]
                if valid[i] and len(win):
                    sm[i] = float(np.mean(win))
            arr[:, k] = sm
        track = [[r[0]] + [None if np.isnan(v) else round(float(v), 4) for v in arr[i]] for i, r in enumerate(track)]
    rolls = [r[5] for r in track if r[5] is not None]
    cx = [r[1] for r in track if r[1] is not None]
    cy = [r[2] for r in track if r[2] is not None]
    fh = [r[4] for r in track if r[4] is not None]
    return {
        "interval": 1 / rate, "track": track, "coverage": round(found / max(1, len(track)), 3),
        "median": {"cx": float(np.median(cx)), "cy": float(np.median(cy)), "h": float(np.median(fh)),
                   "roll": float(np.median(rolls))} if cx else None,
    }


def horizon_angle(path: str, duration: float) -> float | None:
    """Median deviation of strong near-horizontal / near-vertical lines from level (degrees)."""
    n = 8
    fps = max(0.05, n / max(duration, 0.5))
    angles, weights = [], []
    for _, fr in sample_frames(path, duration, fps, 640):
        g = cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(cv2.GaussianBlur(g, (5, 5), 0), 60, 160)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 720, threshold=80, minLineLength=g.shape[1] // 6, maxLineGap=8)
        if lines is None:
            continue
        for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
            a = math.degrees(math.atan2(y2 - y1, x2 - x1))
            ln = math.hypot(x2 - x1, y2 - y1)
            if abs(a) < 15:
                angles.append(a)
                weights.append(ln)
            elif abs(abs(a) - 90) < 15:
                angles.append(a - 90 if a > 0 else a + 90)
                weights.append(ln * 0.7)
    if len(angles) < 4:
        return None
    order = np.argsort(angles)
    a, w = np.array(angles)[order], np.array(weights)[order]
    cw = np.cumsum(w)
    return float(a[np.searchsorted(cw, cw[-1] / 2)])


def suggest_tilt(faces: dict | None, path: str, duration: float) -> dict:
    """Rotation (degrees, ffmpeg sign: positive = clockwise) that levels the shot."""
    # Scene lines (walls, door frames, horizon) show camera tilt. A person's eye line also
    # includes natural head tilt, so it is only a fallback when the scene has no strong lines.
    roll = horizon_angle(path, duration)
    src = "lines"
    if roll is None and faces and faces.get("median") and faces.get("coverage", 0) > 0.3:
        roll = faces["median"]["roll"]
        src = "face"
    if roll is None or abs(roll) < 0.6:
        return {"angle": 0.0, "source": src, "measured": roll}
    return {"angle": round(float(np.clip(-roll, -12, 12)), 2), "source": src, "measured": round(roll, 2)}


def analyze_asset(job, path: str, duration: float) -> dict:
    job.update(0.05, "Colour and exposure")
    color = analyze_color(path, duration)
    job.update(0.25, "Tracking the speaker's face")
    faces = analyze_faces(path, duration, on_progress=lambda p: job.update(0.25 + 0.6 * p))
    job.update(0.88, "Checking horizon")
    tilt = suggest_tilt(faces, path, duration)
    return {"color": color, "faces": faces, "tilt": tilt}
