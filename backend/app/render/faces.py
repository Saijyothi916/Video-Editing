"""Map the analysed face track onto the canvas over time (for text that follows the speaker)."""
from __future__ import annotations

import bisect

from .geometry import clip_geometry
from .timeline import Placed, active_clip


class FaceLookup:
    def __init__(self, project: dict, placed: list[Placed], W: int, H: int):
        self.placed = placed
        self.assets = project.get("assets", {})
        self.W, self.H = W, H

    def at(self, t: float) -> dict | None:
        p = active_clip(self.placed, t)
        if not p:
            return None
        asset = self.assets.get(p.clip["assetId"]) or {}
        tr = ((asset.get("analysis") or {}).get("faces") or {}).get("track")
        if not tr:
            return None
        st = p.to_source(t)
        times = [r[0] for r in tr]
        i = bisect.bisect_left(times, st)
        cands = [tr[j] for j in (i - 1, i) if 0 <= j < len(tr) and tr[j][1] is not None]
        if not cands:
            return None
        r = min(cands, key=lambda r: abs(r[0] - st))
        _, cx, cy, fw, fh = r[:5]
        g = clip_geometry(p.clip, asset, self.W, self.H)
        x, ytop = g.src_to_canvas(cx, cy - fh * 0.62)
        _, ybot = g.src_to_canvas(cx, cy + fh * 0.5)
        return {"x": x, "top": ytop, "h": max(1.0, ybot - ytop)}

    def above_head(self, t0: float, t1: float, margin: float = 0.05) -> tuple[float, float] | None:
        """Average position just above the head over [t0, t1] (stable, no jitter)."""
        pts = [self.at(t0 + (t1 - t0) * k / 6) for k in range(7)]
        pts = [q for q in pts if q]
        if not pts:
            return None
        x = sum(q["x"] for q in pts) / len(pts)
        top = sum(q["top"] for q in pts) / len(pts)
        y = top - margin * self.H
        return (min(self.W * 0.85, max(self.W * 0.15, x)), max(self.H * 0.08, y))
