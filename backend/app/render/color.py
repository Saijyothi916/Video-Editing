"""Per-clip colour/enhancement settings → ffmpeg filters.

Slider ranges are -100..100 (or 0..100 for one-sided controls). The mappings are tuned to
stay natural at the extremes: no skin smoothing, no face changes, only global tone/colour.
"""
from __future__ import annotations

from pathlib import Path

from ..ffutil import esc_filter_path, f
from ..vision.luts import lut_path


def pre_fit_filters(col: dict, cache: Path) -> list[str]:
    """Filters applied at source resolution, before the clip is fitted to the canvas."""
    fl: list[str] = []
    dn = float(col.get("denoise") or 0) + float(col.get("lowLight") or 0) * 0.35
    if dn > 0:
        ls = min(8.0, dn * 0.06)
        fl.append(f"hqdn3d={f(ls)}:{f(ls * 0.75)}:{f(ls * 1.6)}:{f(ls * 1.2)}")
    auto = col.get("auto")
    if auto:
        lo, hi = auto.get("black", [0, 0, 0]), auto.get("white", [1, 1, 1])
        fl.append("colorlevels=" + ":".join(
            f"{c}imin={f(lo[i])}:{c}imax={f(hi[i])}" for i, c in enumerate("rgb")))
    low = float(col.get("lowLight") or 0)
    if low > 0:
        fl.append(f"exposure=exposure={f(low / 100 * 0.9)}:black={f(-low / 100 * 0.015)}")
    exp = float(col.get("exposure") or 0)
    if exp:
        fl.append(f"exposure=exposure={f(exp / 50)}")
    b, c, s = (float(col.get(k) or 0) for k in ("brightness", "contrast", "saturation"))
    gamma = 1 + low / 100 * 0.35 if low > 0 else 1.0
    if b or c or s or gamma != 1:
        con = 1 + c / 100 * (0.6 if c > 0 else 0.5)
        sat = max(0.0, 1 + s / 100 + (low / 100 * 0.08))
        fl.append(f"eq=brightness={f(b / 100 * 0.2)}:contrast={f(con)}:saturation={f(sat)}:gamma={f(gamma)}")
    hl, sh = float(col.get("highlights") or 0), float(col.get("shadows") or 0)
    if hl or sh:
        y1 = min(0.6, max(0.05, 0.25 + sh / 100 * 0.13))
        y2 = min(0.95, max(0.45, 0.75 + hl / 100 * 0.13))
        fl.append(f"curves=master='0/0 0.25/{f(y1)} 0.75/{f(y2)} 1/1'")
    temp, tint = float(col.get("temperature") or 0), float(col.get("tint") or 0)
    if temp:
        # positive = warmer. colortemperature simulates a light of that temperature.
        k = 6500 - temp * 30 if temp > 0 else 6500 - temp * 60
        fl.append(f"colortemperature=temperature={int(k)}:pl=0.7")
    if tint:
        fl.append(f"colorbalance=gm={f(-tint / 100 * 0.15)}:gh={f(-tint / 100 * 0.08)}:gs={f(-tint / 100 * 0.05)}")
    skin = float(col.get("skin") or 0)
    if skin > 0:
        # Natural skin: tame over-red/blotchy skin and pull hue gently toward a warm-neutral
        # skin hue. Colour only in the red/yellow band, no smoothing, no shape changes.
        k = skin / 100
        fl.append(f"huesaturation=hue={f(2.5 * k)}:saturation={f(-0.12 * k)}:intensity={f(0.02 * k)}:colors=r:strength=6")
        fl.append(f"huesaturation=saturation={f(0.05 * k)}:colors=y:strength=4")
    lut = lut_path(cache, col.get("look") or "none", float(col.get("lookIntensity") or 1))
    if lut:
        fl.append(f"lut3d=file='{esc_filter_path(lut)}':interp=tetrahedral")
    return fl


def post_fit_filters(col: dict) -> list[str]:
    """Filters applied at output resolution (so sharpening/grain match the export size)."""
    fl: list[str] = []
    sh = float(col.get("sharpen") or 0)
    if sh > 0:
        fl.append(f"cas=strength={f(min(1.0, sh / 100 * 0.85))}")
    v = float(col.get("vignette") or 0)
    if v > 0:
        fl.append(f"vignette=angle={f(0.15 + v / 100 * 0.55)}")
    g = float(col.get("grain") or 0)
    if g > 0:
        fl.append(f"noise=alls={int(g * 0.18)}:allf=t")
    return fl


def glow_fragment(col: dict, inp: str, out: str, tag: str) -> str | None:
    g = float(col.get("glow") or 0)
    if g <= 0:
        return None
    op = min(0.6, g / 100 * 0.5)
    return (f"[{inp}]format=gbrp,split[{tag}ga][{tag}gb];[{tag}gb]gblur=sigma=24,eq=brightness=0.02[{tag}gc];"
            f"[{tag}ga][{tag}gc]blend=all_mode=screen:all_opacity={f(op)}[{out}]")
