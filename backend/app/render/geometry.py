"""Where a clip's pixels land on the canvas.

Pipeline (same order as the filter graph):
  source (display-oriented) → user crop → quarter turns (transpose) → residual rotation
  (straighten, auto-zoomed so no black corners) → fit into canvas (fill / fit / custom).
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


@dataclass
class ClipGeom:
    src_w: int
    src_h: int
    crop: tuple[float, float, float, float]  # l, t, r, b fractions
    quarter: int          # number of 90° clockwise turns (0..3)
    residual: float       # degrees, applied with auto zoom
    rot_zoom: float
    w1: float             # size after crop + quarter turns
    h1: float
    w2: float             # size after residual-rotation crop
    h2: float
    mode: str
    scaled_w: int
    scaled_h: int
    off_x: float          # fill: crop offset inside scaled frame; fit/custom: top-left on canvas
    off_y: float
    canvas_w: int
    canvas_h: int
    panel_y: float = 0.0  # "panel" mode: the clip fills only a horizontal band of the canvas
    panel_h: float = 0.0

    def norm_src_to_stage2(self, u: float, v: float) -> tuple[float, float]:
        l, t, r, b = self.crop
        u = (u - l) / max(1e-6, 1 - l - r)
        v = (v - t) / max(1e-6, 1 - t - b)
        for _ in range(self.quarter):  # clockwise 90°: (u, v) -> (1 - v, u)
            u, v = 1 - v, u
        if self.residual:
            a = math.radians(self.residual)
            x, y = (u - 0.5) * self.w1, (v - 0.5) * self.h1
            xr = x * math.cos(a) - y * math.sin(a)
            yr = x * math.sin(a) + y * math.cos(a)
            u = xr / self.w2 + 0.5
            v = yr / self.h2 + 0.5
        return u, v

    def src_to_canvas(self, u: float, v: float) -> tuple[float, float]:
        """Normalized source point → canvas pixels."""
        u2, v2 = self.norm_src_to_stage2(u, v)
        if self.mode == "fill":
            return u2 * self.scaled_w - self.off_x, v2 * self.scaled_h - self.off_y
        if self.mode == "panel":
            return u2 * self.scaled_w - self.off_x, v2 * self.scaled_h - self.off_y + self.panel_y
        return self.off_x + u2 * self.scaled_w, self.off_y + v2 * self.scaled_h

    def scale_factor(self) -> float:
        """Canvas pixels per source pixel."""
        return self.scaled_w / self.w2


def clip_geometry(clip: dict, asset: dict, W: int, H: int) -> ClipGeom:
    tr = clip["transform"]
    sw, sh = int(asset.get("width") or W), int(asset.get("height") or H)
    c = tr.get("crop") or {}
    l, t, r, b = (max(0.0, min(0.45, float(c.get(k, 0)))) for k in ("l", "t", "r", "b"))
    cw, ch = sw * (1 - l - r), sh * (1 - t - b)
    total = float(tr.get("rotation") or 0) + float(clip["enhance"].get("tilt") or 0)
    quarter = int(round(total / 90.0)) % 4
    residual = total - round(total / 90.0) * 90.0
    if quarter % 2:
        cw, ch = ch, cw
    w1, h1 = cw, ch
    zoom = 1.0
    if abs(residual) > 0.01:
        a = math.radians(abs(residual))
        zoom = max(math.cos(a) + (h1 / w1) * math.sin(a), math.cos(a) + (w1 / h1) * math.sin(a))
    w2, h2 = w1 / zoom, h1 / zoom
    mode = tr.get("fit", "fill")
    if mode in ("fill", "panel"):
        # panel: cover a full-width band (e.g. the top 40% of a split-screen layout)
        pn = tr.get("panel") or {}
        py = even(H * max(0.0, min(0.9, float(pn.get("y", 0.0))))) if mode == "panel" else 0
        ph = even(H * max(0.1, min(1.0, float(pn.get("h", 0.4))))) if mode == "panel" else H
        ph = min(ph, H - py)
        rf = clip["enhance"].get("reframe") or {}
        z = max(1.0, float(rf.get("zoom") or 1.0))
        s = max(W / w2, ph / h2) * z
        scaled_w, scaled_h = even(w2 * s), even(h2 * s)
        g = ClipGeom(sw, sh, (l, t, r, b), quarter, residual, zoom, w1, h1, w2, h2, mode,
                     scaled_w, scaled_h, 0, 0, W, H, float(py), float(ph))
        cx, cy = float(rf.get("cx", 0.5)), float(rf.get("cy", 0.5))
        if rf:
            cx, cy = g.norm_src_to_stage2(cx, cy)
        g.off_x = max(0.0, min(scaled_w - W, cx * scaled_w - W / 2))
        g.off_y = max(0.0, min(scaled_h - ph, cy * scaled_h - ph / 2))
        g.off_x, g.off_y = float(int(g.off_x)), float(int(g.off_y))
        return g
    s = min(W / w2, H / h2)
    if mode == "custom":
        s *= max(0.05, float(tr.get("scale") or 1))
    scaled_w, scaled_h = even(w2 * s), even(h2 * s)
    cx = W / 2 + (float(tr.get("x") or 0) * W if mode == "custom" else 0)
    cy = H / 2 + (float(tr.get("y") or 0) * H if mode == "custom" else 0)
    return ClipGeom(sw, sh, (l, t, r, b), quarter, residual, zoom, w1, h1, w2, h2, mode,
                    scaled_w, scaled_h, float(int(cx - scaled_w / 2)), float(int(cy - scaled_h / 2)), W, H)
