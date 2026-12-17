"""Bundled fonts (all OFL) and text measurement that matches libass.

libass sizes a font so that (OS/2 usWinAscent + usWinDescent) equals the ASS font size,
so widths are measured with Pillow at the equivalent em size. Variable fonts are shipped
as static Regular/Bold instances so libass and Pillow always use the same outlines.
"""
from __future__ import annotations

import functools
import re

from PIL import ImageFont

from ..config import FONTS_DIR

# family -> (regular file, bold file)
FONTS = {
    "Montserrat": ("Montserrat-Regular.ttf", "Montserrat-Bold.ttf"),
    "Inter": ("Inter-Regular.ttf", "Inter-Bold.ttf"),
    "Anton": ("Anton-Regular.ttf", None),
    "Archivo Black": ("ArchivoBlack-Regular.ttf", None),
    "Playfair Display": ("PlayfairDisplay-Regular.ttf", "PlayfairDisplay-Bold.ttf"),
    "Permanent Marker": ("PermanentMarker-Regular.ttf", None),
    "Space Mono": ("SpaceMono-Bold.ttf", "SpaceMono-Bold.ttf"),
    "Instrument Serif": ("InstrumentSerif-Italic.ttf", None),
    "Noto Sans Telugu": ("NotoSansTelugu-Regular.ttf", "NotoSansTelugu-Bold.ttf"),
    "Inter Black": ("InterBlack-Regular.ttf", None),            # weight 900
    "Noto Sans Telugu Black": ("NotoSansTeluguBlack-Regular.ttf", None),
    "JetBrains Mono": ("JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf"),
}
TELUGU_FONT = "Noto Sans Telugu"
TELUGU_BLACK = "Noto Sans Telugu Black"
HEAVY = {"Inter Black", "Anton", "Archivo Black"}  # Telugu words in these use the Black Telugu face
_telugu = re.compile(r"[ఀ-౿]")
REF = 200  # Pillow measuring size (em px)


def is_telugu(text: str) -> bool:
    return bool(_telugu.search(text or ""))


def font_for(text: str, family: str) -> str:
    if is_telugu(text):
        return TELUGU_BLACK if family in HEAVY else TELUGU_FONT
    return family if family in FONTS else "Montserrat"


def has_bold(family: str) -> bool:
    return bool(FONTS.get(family, FONTS["Montserrat"])[1])


@functools.lru_cache(maxsize=64)
def _font(family: str, bold: bool):
    reg, bld = FONTS.get(family, FONTS["Montserrat"])
    fname = bld if (bold and bld) else reg
    path = FONTS_DIR / fname
    from fontTools.ttLib import TTFont
    tt = TTFont(str(path), lazy=True)
    upem = tt["head"].unitsPerEm
    os2 = tt["OS/2"]
    height_em = (os2.usWinAscent + os2.usWinDescent) / upem
    tt.close()
    # libass fakes bold (wider strokes) when bold is asked of a face without a bold file
    fake_bold = bold and not bld
    return ImageFont.truetype(str(path), REF), height_em, fake_bold


def text_width(text: str, family: str, size: float, bold: bool = True) -> float:
    if not text:
        return 0.0
    fnt, height_em, fake = _font(family, bool(bold))
    em_px = size / height_em
    w = fnt.getlength(text) * em_px / REF
    if fake:
        w += len(text) * em_px * 0.02
    return w


def space_width(family: str, size: float, bold: bool = True) -> float:
    return text_width("a a", family, size, bold) - text_width("aa", family, size, bold)
