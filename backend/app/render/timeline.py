"""Timeline layout: where every clip sits in output time, and source↔timeline mapping.

The main track is magnetic (clips follow each other). A transition INTO clip i overlaps it
with the previous clip by `d`, exactly like ffmpeg's xfade/acrossfade, so the layout here
is also the exact timing the render uses. The frontend mirrors this file in
`frontend/src/state/layout.ts`.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

MIN_CLIP = 1 / 30


@dataclass
class Placed:
    index: int
    clip: dict
    start: float      # timeline start
    duration: float   # timeline duration (after speed)
    trans: float      # overlap with the previous clip (transition length), 0 if none

    @property
    def end(self) -> float:
        return self.start + self.duration

    def to_timeline(self, src_t: float) -> float:
        return self.start + (src_t - self.clip["in"]) / self.clip["speed"]

    def to_source(self, tl_t: float) -> float:
        return self.clip["in"] + (tl_t - self.start) * self.clip["speed"]


def clip_duration(c: dict) -> float:
    return max(MIN_CLIP, (float(c["out"]) - float(c["in"])) / max(0.05, float(c.get("speed") or 1)))


def layout(project: dict) -> list[Placed]:
    out: list[Placed] = []
    t = 0.0
    prev_dur = None
    for i, c in enumerate(project["tracks"]["main"]["clips"]):
        dur = clip_duration(c)
        d = 0.0
        tr = c.get("transition")
        if i > 0 and tr and tr.get("type") not in (None, "none", "cut"):
            d = max(0.0, min(float(tr.get("duration") or 0.5), dur / 2 - 0.01, prev_dur / 2 - 0.01))
            if d < 0.04:
                d = 0.0
        start = t - d
        out.append(Placed(i, c, start, dur, d))
        t = start + dur
        prev_dur = dur
    return out


def total_duration(project: dict) -> float:
    pl = layout(project)
    if pl:
        return pl[-1].end
    ends = [o["start"] + clip_duration(o) for o in project["tracks"]["overlay"]["clips"]]
    ends += [x["start"] + x["duration"] for k in ("text", "stickers") for x in project["tracks"][k]["items"]]
    return max(ends) if ends else 0.0


def active_clip(placed: list[Placed], t: float) -> Placed | None:
    """The clip shown at timeline time t (during a transition: the incoming one after its midpoint)."""
    best = None
    for p in placed:
        if p.start - 1e-6 <= t < p.end:
            if best is None or t >= p.start + p.trans / 2:
                best = p
    if best is None and placed and t >= placed[-1].end - 1e-6:
        best = placed[-1]
    return best


def map_words(project: dict, placed: list[Placed] | None = None) -> list[dict]:
    """Caption words (source time) → timeline words. Words inside removed parts drop out."""
    placed = placed if placed is not None else layout(project)
    words = project["captions"]["words"]
    by_asset: dict[str, list[Placed]] = {}
    for p in placed:
        by_asset.setdefault(p.clip["assetId"], []).append(p)
    out = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        for p in by_asset.get(w.get("assetId"), []):
            c = p.clip
            if c["in"] - 1e-3 <= mid < c["out"] + 1e-3:
                s = max(p.start, p.to_timeline(max(w["start"], c["in"])))
                e = min(p.end, p.to_timeline(min(w["end"], c["out"])))
                if e - s > 0.01:
                    out.append({**w, "start": s, "end": e, "clipId": c["id"]})
    out.sort(key=lambda w: w["start"])
    return out


def slice_project(project: dict, t0: float, t1: float) -> dict:
    """A copy of the project covering only [t0, t1) of the timeline, re-based to start at 0.

    Used for exact preview frames and short preview renders. Transitions that start
    before t0 are dropped (the frame shows the incoming clip).
    """
    p = copy.deepcopy(project)
    placed = layout(project)
    clips = []
    for pl in placed:
        if pl.end <= t0 + 1e-6 or pl.start >= t1 - 1e-6:
            continue
        c = copy.deepcopy(pl.clip)
        sp = c["speed"]
        if pl.start < t0:
            c["in"] = c["in"] + (t0 - pl.start) * sp
            c["transition"] = None
        if pl.end > t1:
            c["out"] = c["in"] + (t1 - max(t0, pl.start)) * sp
        if not clips:
            c["transition"] = None
        clips.append(c)
    # If a transition overlapped t0, keep only the clip active at t0.
    act = active_clip(placed, t0)
    if len(clips) > 1 and act:
        drop = {pl.clip["id"] for pl in placed if pl is not act and pl.start - 1e-6 <= t0 < pl.end}
        clips = [c for c in clips if c["id"] not in drop]
        if clips:
            clips[0]["transition"] = None
    p["tracks"]["main"]["clips"] = clips
    for key in ("overlay", "audio"):
        keep = []
        for o in p["tracks"][key]["clips"]:
            sp = o.get("speed", 1.0) or 1.0
            dur = (o["out"] - o["in"]) / sp
            s, e = o["start"], o["start"] + dur
            if e <= t0 or s >= t1:
                continue
            if s < t0:
                o["in"] += (t0 - s) * sp
                o["start"] = t0
            o["start"] -= t0
            o["out"] = min(o["out"], o["in"] + (t1 - t0 - o["start"]) * sp)
            keep.append(o)
        p["tracks"][key]["clips"] = keep
    keep = []
    for it in p["tracks"]["effects"]["items"]:
        s, e = it["start"], it["start"] + it["duration"]
        if e <= t0 or s >= t1:
            continue
        keep.append({**it, "start": s - t0})  # may be negative: zoom curves use absolute time
    p["tracks"]["effects"]["items"] = keep
    # Text, stickers and captions are rendered from the *unsliced* project (ASS events in
    # original timeline time); the graph shifts timestamps by t0 around the ass filter.
    p["_slice"] = {"t0": t0, "t1": t1, "total": total_duration(project)}
    p["_source"] = copy.deepcopy(project)
    return p
