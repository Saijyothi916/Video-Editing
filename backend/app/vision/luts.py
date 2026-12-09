"""Colour looks, generated as real 33³ 3D LUTs (.cube) and applied with ffmpeg's lut3d.

Every look protects skin: saturation/hue moves are reduced in the skin hue band so faces
stay natural. Intensity blends the look with the identity LUT.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

SIZE = 33

LOOKS = {
    "none": "No look",
    "dslr": "DSLR natural: gentle S-curve, soft highlight roll-off, rich but true colour",
    "cinematic": "Cinematic teal & orange: cool shadows, warm skin and highlights",
    "film": "Warm film: lifted blacks, warm mids, muted greens",
    "moody": "Moody: darker, desaturated, cool shadows",
    "golden": "Golden hour: warm, glowing highlights",
    "clean": "Clean & bright: airy, low contrast, neutral-cool",
    "vivid": "Vivid: punchy colour, skin-protected vibrance",
    "vintage": "Vintage: faded blacks, warm cast, green shadows",
    "bw": "Black & white: rich contrast monochrome",
}


def _luma(rgb):
    return rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722


def _s_curve(x, amount):
    s = x * x * (3 - 2 * x)
    return x + amount * (s - x)


def _rolloff(x, knee=0.8):
    """Soft highlight compression above the knee (DSLR-like shoulder)."""
    over = np.clip(x - knee, 0, None)
    return np.where(x > knee, knee + (1 - knee) * (1 - np.exp(-over / (1 - knee) * 1.6)) / (1 - np.exp(-1.6)), x)


def _skin_mask(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.max(rgb, axis=-1)
    mn = np.min(rgb, axis=-1)
    d = mx - mn + 1e-6
    hue = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    sat = d / (mx + 1e-6)
    band = np.clip(1 - np.abs(hue - 25) / 25, 0, 1)  # 0..50 degrees, peak at 25 (skin)
    return band * np.clip(sat * 3, 0, 1) * np.clip((sat < 0.75) * 1.0, 0, 1)


def _saturate(rgb, amount, protect=None):
    y = _luma(rgb)[..., None]
    k = amount if protect is None else amount * (1 - 0.7 * protect)[..., None]
    return y + (rgb - y) * (1 + k)


def _vibrance(rgb, amount, protect):
    mx = np.max(rgb, axis=-1)
    mn = np.min(rgb, axis=-1)
    sat = (mx - mn) / (mx + 1e-6)
    k = amount * (1 - sat) * (1 - 0.7 * protect)
    y = _luma(rgb)[..., None]
    return y + (rgb - y) * (1 + k[..., None])


def _split_tone(rgb, shadow, highlight, amount=1.0):
    y = _luma(rgb)[..., None]
    ws = (1 - y) ** 2
    wh = y ** 2
    return rgb + amount * (ws * (np.array(shadow) - 0.5) * 0.25 + wh * (np.array(highlight) - 0.5) * 0.25)


def apply_look(rgb: np.ndarray, look: str) -> np.ndarray:
    skin = _skin_mask(rgb)
    x = rgb.copy()
    if look == "dslr":
        x = _s_curve(x, 0.35)
        x = _rolloff(x, 0.82)
        x = _vibrance(x, 0.25, skin)
        x = x * np.array([1.012, 1.0, 0.985])
    elif look == "cinematic":
        x = _s_curve(x, 0.4)
        x = _split_tone(x, (0.30, 0.55, 0.62), (0.68, 0.55, 0.42), 1.2)
        x = _saturate(x, -0.08, skin)
        x = _rolloff(x, 0.85)
        x = 0.02 + x * 0.98
    elif look == "film":
        x = 0.05 + x * 0.93
        x = _s_curve(x, 0.25)
        x = x * np.array([1.04, 1.0, 0.94])
        g_dom = np.clip((x[..., 1] - np.maximum(x[..., 0], x[..., 2])) * 4, 0, 1)[..., None]
        x = x * (1 - 0.35 * g_dom) + _luma(x)[..., None] * 0.35 * g_dom
        x = _rolloff(x, 0.8)
    elif look == "moody":
        x = x ** 1.12
        x = _s_curve(x, 0.3)
        x = _saturate(x, -0.3, skin)
        x = _split_tone(x, (0.35, 0.45, 0.62), (0.55, 0.52, 0.48), 1.0)
    elif look == "golden":
        x = x * np.array([1.07, 1.01, 0.88])
        x = _split_tone(x, (0.55, 0.48, 0.40), (0.75, 0.6, 0.35), 0.9)
        x = _s_curve(x, 0.2)
        x = _rolloff(x, 0.8)
    elif look == "clean":
        x = 0.03 + x * 0.97
        x = x ** 0.9
        x = _s_curve(x, -0.1)
        x = x * np.array([0.99, 1.0, 1.02])
        x = _vibrance(x, 0.12, skin)
    elif look == "vivid":
        x = _s_curve(x, 0.3)
        x = _vibrance(x, 0.55, skin)
        x = _rolloff(x, 0.85)
    elif look == "vintage":
        x = 0.07 + x * 0.88
        x = _split_tone(x, (0.42, 0.58, 0.45), (0.66, 0.58, 0.45), 1.0)
        x = _saturate(x, -0.2, skin)
    elif look == "bw":
        y = _luma(x)
        y = _s_curve(y, 0.45)
        x = np.stack([y, y, y], axis=-1)
    return np.clip(x, 0, 1)


def identity_grid(size: int = SIZE) -> np.ndarray:
    r = np.linspace(0, 1, size)
    # .cube order: red varies fastest, then green, then blue
    b, g, rr = np.meshgrid(r, r, r, indexing="ij")
    return np.stack([rr, g, b], axis=-1).reshape(-1, 3)


def write_cube(path: Path, look: str, intensity: float = 1.0, size: int = SIZE) -> Path:
    grid = identity_grid(size)
    out = apply_look(grid, look)
    out = grid + (out - grid) * float(np.clip(intensity, 0, 1))
    lines = [f'TITLE "{look}"', f"LUT_3D_SIZE {size}"]
    lines += [f"{a:.6f} {b:.6f} {c:.6f}" for a, b, c in np.clip(out, 0, 1)]
    path.write_text("\n".join(lines) + "\n")
    return path


def lut_path(cache: Path, look: str, intensity: float) -> Path | None:
    if look in (None, "", "none") or look not in LOOKS:
        return None
    i = round(float(intensity), 2)
    p = cache / f"look_{look}_{int(i * 100)}.cube"
    if not p.is_file():
        write_cube(p, look, i)
    return p
