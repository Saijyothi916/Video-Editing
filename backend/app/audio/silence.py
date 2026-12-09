"""Find pauses and remove them from the timeline.

Detection is energy based (20 ms RMS) with an adaptive threshold set from the clip's own
noise floor, so it works for quiet rooms and noisy streets alike. Each pause keeps a small
pad on both sides so cuts land between words, not on them.
"""
from __future__ import annotations

import copy

import numpy as np

from .. import ffutil
from ..schema import uid

SR = 16000
HOP = 320  # 20 ms


def rms_db(audio: np.ndarray) -> np.ndarray:
    n = len(audio) // HOP
    if n == 0:
        return np.zeros(0)
    frames = audio[: n * HOP].reshape(n, HOP)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def detect_silences(path: str, min_silence: float = 0.45, threshold_db: float | None = None) -> dict:
    audio = ffutil.decode_audio(path, sr=SR)
    db = rms_db(audio)
    if len(db) == 0:
        return {"threshold": -60, "silences": [], "duration": 0}
    floor = float(np.percentile(db, 10))
    speech = float(np.percentile(db, 90))
    if threshold_db is None:
        threshold_db = float(np.clip(floor + max(8.0, (speech - floor) * 0.3), -55, -24))
    quiet = db < threshold_db
    # smooth: ignore sub-60ms blips
    k = 3
    quiet = np.convolve(quiet.astype(float), np.ones(k) / k, mode="same") > 0.5
    sil = []
    start = None
    step = HOP / SR
    for i, q in enumerate(np.append(quiet, False)):
        if q and start is None:
            start = i
        elif not q and start is not None:
            s, e = start * step, i * step
            if e - s >= min_silence:
                sil.append([round(s, 3), round(e, 3)])
            start = None
    return {"threshold": round(threshold_db, 1), "silences": sil, "duration": len(audio) / SR}


def remove_silences(project: dict, silences_by_asset: dict, pad: float = 0.1,
                    min_keep: float = 0.2) -> tuple[dict, float]:
    """Split main-track clips around pauses. Returns (new project, seconds removed)."""
    p = copy.deepcopy(project)
    new_clips = []
    removed = 0.0
    for c in p["tracks"]["main"]["clips"]:
        sil = silences_by_asset.get(c["assetId"]) or []
        cuts = []
        for s, e in sil:
            s2, e2 = max(c["in"], s + pad), min(c["out"], e - pad)
            if e2 - s2 > 0.12:
                cuts.append((s2, e2))
        if not cuts:
            new_clips.append(c)
            continue
        pos = c["in"]
        first = True
        for s, e in cuts:
            if s - pos >= min_keep:
                nc = copy.deepcopy(c)
                nc["id"] = c["id"] if first else uid("c_")
                nc["in"], nc["out"] = pos, s
                if not first:
                    nc["transition"] = None
                new_clips.append(nc)
                first = False
            removed += (e - max(s, pos)) / c["speed"] if e > pos else 0
            pos = max(pos, e)
        if c["out"] - pos >= min_keep:
            nc = copy.deepcopy(c)
            nc["id"] = c["id"] if first else uid("c_")
            nc["in"], nc["out"] = pos, c["out"]
            if not first:
                nc["transition"] = None
            new_clips.append(nc)
    p["tracks"]["main"]["clips"] = new_clips
    return p, round(removed, 2)
