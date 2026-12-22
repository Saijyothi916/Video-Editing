"""Build one .ass subtitle script for captions, text graphics and stickers.

libass renders it inside the ffmpeg graph, so text is drawn at export resolution with
proper outlines, shadows and anti-aliasing. Every caption word is its own positioned
event, which is what makes per-word pop/bounce/slide and active-word pills possible.
Coordinates are in the base canvas (e.g. 1080x1920); libass scales to the output size.
"""
from __future__ import annotations

import math
import re

from ..render.faces import FaceLookup
from ..render.timeline import Placed, layout, map_words
from .fonts import font_for, is_telugu, space_width, text_width

CAPTION_PRESETS = {
    "creator": {"font": "Montserrat", "bold": True, "size": 88, "uppercase": True, "color": "#FFFFFF",
                "hlColor": "#FFD400", "activeColor": "#FFD400", "highlightActive": True, "outline": 7,
                "outlineColor": "#000000", "shadow": 3, "bg": "none", "animation": "pop", "maxWords": 3,
                "maxChars": 20, "hlScale": 1.15, "lines": 1, "position": 0.70},
    "karaoke": {"font": "Montserrat", "bold": True, "size": 72, "uppercase": True, "color": "#FFFFFF",
                "hlColor": "#FFD400", "activeColor": "#FFD400", "highlightActive": True, "outline": 6,
                "outlineColor": "#000000", "shadow": 2, "bg": "none", "animation": "karaoke", "maxWords": 5,
                "maxChars": 28, "hlScale": 1.0, "lines": 2, "position": 0.72},
    "bounce": {"font": "Archivo Black", "bold": False, "size": 84, "uppercase": True, "color": "#FFFFFF",
               "hlColor": "#3CFF7A", "activeColor": "#3CFF7A", "highlightActive": True, "outline": 7,
               "outlineColor": "#000000", "shadow": 4, "bg": "none", "animation": "bounce", "maxWords": 2,
               "maxChars": 16, "hlScale": 1.12, "lines": 1, "position": 0.68},
    "pill": {"font": "Inter", "bold": True, "size": 66, "uppercase": False, "color": "#FFFFFF",
             "hlColor": "#FFD400", "activeColor": "#7C5CFF", "highlightActive": True, "outline": 0,
             "outlineColor": "#000000", "shadow": 2, "bg": "pill", "bgColor": "#7C5CFF", "bgOpacity": 1.0,
             "animation": "word", "maxWords": 4, "maxChars": 24, "hlScale": 1.0, "lines": 1, "position": 0.72},
    "minimal": {"font": "Inter", "bold": True, "size": 56, "uppercase": False, "color": "#FFFFFF",
                "hlColor": "#FFE27A", "activeColor": "#FFFFFF", "highlightActive": False, "outline": 0,
                "outlineColor": "#000000", "shadow": 0, "bg": "box", "bgColor": "#000000", "bgOpacity": 0.55,
                "animation": "fade", "maxWords": 6, "maxChars": 32, "hlScale": 1.0, "lines": 2, "position": 0.78},
    "subtitle": {"font": "Inter", "bold": False, "size": 50, "uppercase": False, "color": "#FFFFFF",
                 "hlColor": "#FFFFFF", "activeColor": "#FFFFFF", "highlightActive": False, "outline": 3,
                 "outlineColor": "#000000", "shadow": 2, "bg": "none", "animation": "none", "maxWords": 12,
                 "maxChars": 42, "hlScale": 1.0, "lines": 2, "position": 0.86},
    "neon": {"font": "Anton", "bold": False, "size": 92, "uppercase": True, "color": "#FFFFFF",
             "hlColor": "#2EF2FF", "activeColor": "#2EF2FF", "highlightActive": True, "outline": 5,
             "outlineColor": "#0A0030", "shadow": 0, "bg": "none", "animation": "slide", "maxWords": 2,
             "maxChars": 16, "hlScale": 1.1, "lines": 1, "position": 0.66},
    # SQL Reel workflow: script phrases, Inter weight 900, white with soft shadow, keywords amber
    "sqlreel": {"font": "Inter Black", "bold": False, "size": 58, "uppercase": False, "color": "#FFFFFF",
                "hlColor": "#FFB224", "activeColor": "#FFFFFF", "highlightActive": False, "outline": 0,
                "outlineColor": "#000000", "shadow": 3, "bg": "none", "animation": "phrase", "mode": "phrases",
                "maxWords": 40, "maxChars": 90, "hlScale": 1.0, "lines": 2, "position": 0.865},
    # ---- Instagram styles
    "hype": {"font": "Montserrat", "bold": True, "size": 92, "uppercase": True, "color": "#FFFFFF",
             "hlColor": "#FFE600", "activeColor": "#2BE36B", "highlightActive": True, "outline": 8,
             "outlineColor": "#000000", "shadow": 2, "bg": "none", "animation": "pop", "maxWords": 2,
             "maxChars": 16, "hlScale": 1.2, "lines": 1, "position": 0.66},
    "beast": {"font": "Anton", "bold": False, "size": 118, "uppercase": True, "color": "#FFFFFF",
              "hlColor": "#FF3B3B", "activeColor": "#FFE600", "highlightActive": True, "outline": 10,
              "outlineColor": "#000000", "shadow": 5, "bg": "none", "animation": "zoom", "maxWords": 1,
              "maxChars": 14, "hlScale": 1.0, "lines": 1, "position": 0.62},
    "clean-box": {"font": "Inter", "bold": True, "size": 58, "uppercase": False, "color": "#FFFFFF",
                  "hlColor": "#7FE3FF", "activeColor": "#7FE3FF", "highlightActive": True, "outline": 0,
                  "outlineColor": "#000000", "shadow": 0, "bg": "box", "bgColor": "#0B0B0F", "bgOpacity": 0.62,
                  "animation": "fade", "maxWords": 6, "maxChars": 32, "hlScale": 1.0, "lines": 2, "position": 0.78},
    "elegant": {"font": "Playfair Display", "bold": True, "size": 76, "uppercase": False, "color": "#FDF6E3",
                "hlColor": "#E9B96E", "activeColor": "#FDF6E3", "highlightActive": False, "outline": 0,
                "outlineColor": "#000000", "shadow": 4, "bg": "none", "animation": "blur", "maxWords": 4,
                "maxChars": 26, "hlScale": 1.0, "lines": 2, "position": 0.72},
    "handwritten": {"font": "Permanent Marker", "bold": False, "size": 80, "uppercase": False, "color": "#FFFFFF",
                    "hlColor": "#FF6B6B", "activeColor": "#FFD84D", "highlightActive": True, "outline": 5,
                    "outlineColor": "#000000", "shadow": 3, "bg": "none", "animation": "rotate", "maxWords": 3,
                    "maxChars": 20, "hlScale": 1.08, "lines": 1, "position": 0.7},
    "yellow-box": {"font": "Montserrat", "bold": True, "size": 74, "uppercase": True, "color": "#FFFFFF",
                   "hlColor": "#FFE600", "activeColor": "#FFE600", "highlightActive": True, "outline": 5,
                   "outlineColor": "#000000", "shadow": 0, "bg": "pill", "bgColor": "#FFE600", "bgOpacity": 1.0,
                   "pillText": "#111111", "animation": "word", "maxWords": 3, "maxChars": 20, "hlScale": 1.0,
                   "lines": 1, "position": 0.7},
    "hollow": {"font": "Archivo Black", "bold": False, "size": 96, "uppercase": True, "color": "#FFFFFF",
               "hlColor": "#FFE600", "activeColor": "#FFFFFF", "highlightActive": True, "outline": 4,
               "outlineColor": "#FFFFFF", "shadow": 0, "fillOpacity": 0.0, "bg": "none", "animation": "pop",
               "maxWords": 2, "maxChars": 14, "hlScale": 1.06, "lines": 1, "position": 0.66},
    "one-word": {"font": "Anton", "bold": False, "size": 140, "uppercase": True, "color": "#FFFFFF",
                 "hlColor": "#FFE600", "activeColor": "#FFFFFF", "highlightActive": False, "outline": 9,
                 "outlineColor": "#000000", "shadow": 4, "bg": "none", "animation": "zoom", "maxWords": 1,
                 "maxChars": 12, "hlScale": 1.0, "lines": 1, "position": 0.6},
    "comic": {"font": "Archivo Black", "bold": False, "size": 84, "uppercase": True, "color": "#FFE600",
              "hlColor": "#FF4D4D", "activeColor": "#FFFFFF", "highlightActive": True, "outline": 9,
              "outlineColor": "#000000", "shadow": 6, "bg": "none", "animation": "drop", "maxWords": 2,
              "maxChars": 16, "hlScale": 1.1, "lines": 1, "position": 0.68},
    "shake": {"font": "Anton", "bold": False, "size": 98, "uppercase": True, "color": "#FFFFFF",
              "hlColor": "#FF2E63", "activeColor": "#FF2E63", "highlightActive": True, "outline": 7,
              "outlineColor": "#000000", "shadow": 3, "bg": "none", "animation": "shake", "maxWords": 2,
              "maxChars": 14, "hlScale": 1.12, "lines": 1, "position": 0.66},
    "pink-glow": {"font": "Montserrat", "bold": True, "size": 82, "uppercase": True, "color": "#FFFFFF",
                  "hlColor": "#FF8AD8", "activeColor": "#FF8AD8", "highlightActive": True, "outline": 4,
                  "outlineColor": "#FF2E9A", "shadow": 0, "glow": True, "bg": "none", "animation": "slide",
                  "maxWords": 3, "maxChars": 18, "hlScale": 1.1, "lines": 1, "position": 0.68},
    "telugu-pop": {"font": "Inter Black", "bold": False, "size": 80, "uppercase": False, "color": "#FFFFFF",
                   "hlColor": "#FFD400", "activeColor": "#FFD400", "highlightActive": True, "outline": 6,
                   "outlineColor": "#000000", "shadow": 3, "bg": "none", "animation": "pop", "maxWords": 3,
                   "maxChars": 22, "hlScale": 1.1, "lines": 2, "position": 0.7},
    "typewriter": {"font": "Space Mono", "bold": True, "size": 58, "uppercase": False, "color": "#FFFFFF",
                   "hlColor": "#FF5C5C", "activeColor": "#FFFFFF", "highlightActive": False, "outline": 0,
                   "outlineColor": "#000000", "shadow": 0, "bg": "box", "bgColor": "#111111", "bgOpacity": 0.8,
                   "animation": "typewriter", "maxWords": 5, "maxChars": 28, "hlScale": 1.0, "lines": 2,
                   "position": 0.74},
}


# ---------------------------------------------------------------- primitives

def ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_color(hexc: str) -> str:
    h = (hexc or "#FFFFFF").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    h = (h + "000000")[:6]
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{b}{g}{r}&".upper()


def ass_alpha(opacity: float) -> str:
    a = int(round((1 - max(0.0, min(1.0, opacity))) * 255))
    return f"&H{a:02X}&"


def esc(text: str) -> str:
    return (text or "").replace("\\", "⧵").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def rounded_rect(w: float, h: float, r: float) -> str:
    r = max(0.0, min(r, w / 2, h / 2))
    k = 0.4477 * r  # bezier handle offset for quarter circles
    w, h = round(w, 1), round(h, 1)
    return (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - r + (r - k):.1f} 0 {w:.1f} {k:.1f} {w:.1f} {r:.1f} "
            f"l {w:.1f} {h - r:.1f} b {w:.1f} {h - k:.1f} {w - k:.1f} {h:.1f} {w - r:.1f} {h:.1f} "
            f"l {r:.1f} {h:.1f} b {k:.1f} {h:.1f} 0 {h - k:.1f} 0 {h - r:.1f} "
            f"l 0 {r:.1f} b 0 {k:.1f} {k:.1f} 0 {r:.1f} 0")


def _poly_star(points: int, r_out: float, r_in: float, cx=50, cy=50, rot=-90) -> str:
    pts = []
    for i in range(points * 2):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(rot + i * 180 / points)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    s = f"m {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"l {x:.1f} {y:.1f}" for x, y in pts[1:])
    return s


def _circle(cx, cy, r, ccw=False) -> str:
    k = 0.5523 * r
    if not ccw:
        return (f"m {cx:.1f} {cy - r:.1f} b {cx + k:.1f} {cy - r:.1f} {cx + r:.1f} {cy - k:.1f} {cx + r:.1f} {cy:.1f} "
                f"b {cx + r:.1f} {cy + k:.1f} {cx + k:.1f} {cy + r:.1f} {cx:.1f} {cy + r:.1f} "
                f"b {cx - k:.1f} {cy + r:.1f} {cx - r:.1f} {cy + k:.1f} {cx - r:.1f} {cy:.1f} "
                f"b {cx - r:.1f} {cy - k:.1f} {cx - k:.1f} {cy - r:.1f} {cx:.1f} {cy - r:.1f}")
    return (f"m {cx:.1f} {cy - r:.1f} b {cx - k:.1f} {cy - r:.1f} {cx - r:.1f} {cy - k:.1f} {cx - r:.1f} {cy:.1f} "
            f"b {cx - r:.1f} {cy + k:.1f} {cx - k:.1f} {cy + r:.1f} {cx:.1f} {cy + r:.1f} "
            f"b {cx + k:.1f} {cy + r:.1f} {cx + r:.1f} {cy + k:.1f} {cx + r:.1f} {cy:.1f} "
            f"b {cx + r:.1f} {cy - k:.1f} {cx + k:.1f} {cy - r:.1f} {cx:.1f} {cy - r:.1f}")


SHAPES = {  # all drawn in a 100x100 box, pointing right where directional
    "arrow": "m 0 38 l 58 38 l 58 14 l 100 50 l 58 86 l 58 62 l 0 62",
    "pointer": "m 0 38 l 58 38 l 58 14 l 100 50 l 58 86 l 58 62 l 0 62",
    "chevrons": ("m 0 20 l 14 20 l 34 50 l 14 80 l 0 80 l 20 50 m 33 20 l 47 20 l 67 50 l 47 80 l 33 80 l 53 50 "
                 "m 66 20 l 80 20 l 100 50 l 80 80 l 66 80 l 86 50"),
    "star": _poly_star(5, 50, 21),
    "burst": _poly_star(12, 50, 34),
    "sparkle": _poly_star(4, 50, 12, rot=-90),
    "heart": ("m 50 92 b 12 62 0 44 0 28 b 0 10 14 0 28 0 b 40 0 47 8 50 16 b 53 8 60 0 72 0 "
              "b 86 0 100 10 100 28 b 100 44 88 62 50 92"),
    "check": "m 6 52 l 21 37 l 40 56 l 80 14 l 95 29 l 40 84",
    "cross": ("m 15 0 l 50 35 l 85 0 l 100 15 l 65 50 l 100 85 l 85 100 l 50 65 l 15 100 l 0 85 "
              "l 35 50 l 0 15"),
    "circle": _circle(50, 50, 50) + " " + _circle(50, 50, 42, ccw=True),
    "dot": _circle(50, 50, 50),
    "underline": "m 0 58 b 30 44 70 40 100 46 l 100 58 b 70 52 30 56 0 70",
    "like": ("m 4 42 l 24 42 l 24 96 l 4 96 m 30 44 l 48 8 b 56 0 66 6 64 16 l 60 38 l 90 38 "
             "b 100 38 102 48 98 54 l 88 90 b 86 96 82 98 76 98 l 30 98"),
    "bell": ("m 50 4 b 26 4 20 26 20 44 l 20 64 l 8 78 l 92 78 l 80 64 l 80 44 b 80 26 74 4 50 4 "
             "m 38 84 b 38 98 62 98 62 84"),
}
STICKER_LABELS = {
    "arrow": "Arrow", "pointer": "Pointer", "chevrons": "Chevrons", "star": "Star", "burst": "Burst",
    "sparkle": "Sparkle", "heart": "Heart", "check": "Check", "cross": "Cross", "circle": "Circle ring",
    "dot": "Dot", "underline": "Underline swoosh", "like": "Thumbs up", "bell": "Bell",
}


class AssDoc:
    def __init__(self, W: int, H: int):
        self.W, self.H = W, H
        self.events: list[tuple[int, float, float, str]] = []

    def add(self, layer: int, start: float, end: float, text: str) -> None:
        if end - start >= 0.01:
            self.events.append((layer, start, end, text))

    def render(self) -> str:
        head = [
            "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {self.W}", f"PlayResY: {self.H}",
            "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Base,Montserrat,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
            "", "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
        ev = [f"Dialogue: {l},{ass_time(s)},{ass_time(e)},Base,,0,0,0,,{t}"
              for l, s, e, t in sorted(self.events, key=lambda x: (x[1], x[0]))]
        return "\n".join(head + ev) + "\n"


def font_tags(family: str, size: float, bold: bool, color: str, outline: float, outline_color: str,
              shadow: float, alpha: str = "&H00&") -> str:
    if outline <= 0 and shadow > 0:
        # soft shadow: a wide, translucent, blurred border plus a soft drop shadow. libass
        # blurs only the border/shadow when a border exists, so the letters stay crisp.
        return (f"\\fn{family}\\fs{size:.0f}\\b{1 if bold else 0}\\1c{ass_color(color)}\\1a{alpha}"
                f"\\3c&H000000&\\3a&HA0&\\bord{shadow * 1.2:.1f}\\4c&H000000&\\4a&H80&\\shad{shadow:.1f}\\blur{shadow * 1.3:.1f}")
    return (f"\\fn{family}\\fs{size:.0f}\\b{1 if bold else 0}\\1c{ass_color(color)}\\1a{alpha}"
            f"\\3c{ass_color(outline_color)}\\bord{outline:.1f}\\4c&H000000&\\4a&H70&\\shad{shadow:.1f}")


# ---------------------------------------------------------------- captions

def chunk_words(words: list[dict], style: dict) -> list[list[dict]]:
    """Group words into on-screen caption chunks.

    Script captions (words carrying "br" phrase marks, style mode "phrases") break only at
    the script's phrase ends; speech captions break on size, punctuation and pauses."""
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    max_w, max_c = int(style.get("maxWords") or 3), int(style.get("maxChars") or 22)
    phrases = style.get("mode") == "phrases" and any("br" in w for w in words)
    for w in words:
        if cur:
            gap = w["start"] - cur[-1]["end"]
            if phrases:
                brk = bool(cur[-1].get("br")) or gap > 1.5
            else:
                chars = sum(len(x["text"]) + 1 for x in cur) + len(w["text"])
                last = cur[-1]["text"].rstrip()[-1:]
                brk = gap > 0.6 or len(cur) >= max_w or chars > max_c or (last in ".?!,;:" and len(cur) >= 2) \
                    or last in ".?!"
            if brk:
                chunks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def _display(word: str, upper: bool) -> str:
    w = word.strip()
    if upper and not is_telugu(w):
        w = w.upper()
    return w


def _layout_chunk(chunk, style, W, H):
    size = float(style["size"])
    family = style["font"]
    bold = bool(style.get("bold", True))
    toks = []
    for w in chunk:
        t = _display(w["text"], style.get("uppercase"))
        fam = font_for(t, family)
        toks.append((w, t, fam, text_width(t, fam, size, bold)))
    # the active word grows by hlScale around its centre: reserve that room so it never
    # overlaps its neighbours, plus the outline on both sides
    grow = float(style.get("hlScale") or 1.0) if style.get("highlightActive", True) else 1.0
    toks = [(w, t, fam, tw, tw * grow + float(style.get("outline") or 0)) for (w, t, fam, tw) in toks]
    sp = space_width(family, size, bold) * 1.0 + (size * 0.25 if style.get("bg") == "pill" else 0)
    max_line = W * 0.86
    lines: list[list] = [[]]
    widths = [0.0]
    max_lines = max(1, int(style.get("lines") or 1))
    for tok in toks:
        add = tok[4] + (sp if lines[-1] else 0)
        if lines[-1] and widths[-1] + add > max_line and len(lines) < max(2, max_lines):
            lines.append([])
            widths.append(0.0)
            add = tok[4]
        lines[-1].append(tok)
        widths[-1] += add
    line_h = size * 1.18
    y0 = float(style["position"]) * H - (len(lines) - 1) * line_h / 2
    placed = []
    for li, (ln, lw) in enumerate(zip(lines, widths)):
        x = W / 2 - lw / 2
        y = y0 + li * line_h
        for tok in ln:
            placed.append({"w": tok[0], "text": tok[1], "font": tok[2], "x": x + tok[4] / 2, "y": y, "width": tok[3]})
            x += tok[4] + sp
    return placed, widths, line_h, y0


def caption_events(doc: AssDoc, project: dict, placed_clips: list[Placed]) -> None:
    caps = project["captions"]
    if not caps.get("enabled"):
        return
    style = caps["style"]
    words = [w for w in map_words(project, placed_clips) if w["text"].strip()]
    if not words:
        return
    W, H = doc.W, doc.H
    anim = style.get("animation", "pop")
    size = float(style["size"])
    bold = bool(style.get("bold", True))
    color, hl, act = style["color"], style["hlColor"], style.get("activeColor") or style["hlColor"]
    outline, oc, shadow = float(style["outline"]), style["outlineColor"], float(style["shadow"])
    hl_scale = float(style.get("hlScale") or 1.0) * 100
    highlight_active = bool(style.get("highlightActive", True))
    bg = style.get("bg", "none")
    chunks = chunk_words(words, style)
    for ci, ch in enumerate(chunks):
        c_start = ch[0]["start"]
        nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else ch[-1]["end"] + 0.6
        c_end = max(ch[-1]["end"] + 0.05, min(nxt, ch[-1]["end"] + 0.7))
        if c_end - c_start < 0.3:
            c_end = c_start + 0.3
        if ci + 1 < len(chunks) and nxt > c_start + 0.05:
            c_end = min(c_end, nxt)  # never overlap the next caption
        items, widths, line_h, y0 = _layout_chunk(ch, style, W, H)
        if bg == "box":
            pad_x, pad_y = size * 0.35, size * 0.18
            bw = max(widths) + pad_x * 2
            bh = line_h * len(widths) + pad_y * 2 - (line_h - size)
            x0, yb = W / 2 - bw / 2, y0 - size / 2 - pad_y
            fade = "\\fad(120,80)" if anim not in ("none",) else ""
            doc.add(0, c_start, c_end,
                    f"{{\\an7\\pos({x0:.1f},{yb:.1f})\\bord0\\shad0\\1c{ass_color(style['bgColor'])}"
                    f"\\1a{ass_alpha(style.get('bgOpacity', 0.55))}{fade}\\p1}}{rounded_rect(bw, bh, size * 0.28)}")
        for k, it in enumerate(items):
            w = it["w"]
            base_color = hl if w.get("hl") else color
            fam = it["font"]
            x, y = it["x"], it["y"]
            txt = esc(it["text"])
            tags = font_tags(fam, size, bold, base_color, outline, oc, shadow)
            nxt_w = items[k + 1]["w"]["start"] if k + 1 < len(items) else c_end
            act_end = max(w["end"], min(nxt_w, c_end))
            if anim == "karaoke":
                delay = int(round((w["start"] - c_start) * 100))
                dur = max(1, int(round((w["end"] - w["start"]) * 100)))
                fill = hl if w.get("hl") else act
                doc.add(2, c_start, c_end,
                        f"{{\\an5\\pos({x:.1f},{y:.1f}){font_tags(fam, size, bold, fill, outline, oc, shadow)}"
                        f"\\2c{ass_color(color)}\\fad(100,60)\\k{delay}\\kf{dur}}}{txt}")
                continue
            fill_a = ass_alpha(float(style["fillOpacity"])) if style.get("fillOpacity") is not None and \
                float(style["fillOpacity"]) < 1 else "&H00&"
            glow = "\\blur3" if style.get("glow") else ""
            if anim == "phrase":  # whole phrase fades in together, no per-word animation
                doc.add(3, c_start, c_end, f"{{\\an5\\pos({x:.1f},{y:.1f}){tags}\\fad(120,90)}}{txt}")
                continue
            appear = w["start"] if anim in ("pop", "bounce", "slide", "fade", "typewriter", "zoom", "drop", "rotate",
                                            "blur", "shake") else c_start
            appear = max(c_start, min(appear, act_end - 0.02))
            pieces = []
            if appear < w["start"] - 0.01:
                pieces.append((appear, w["start"], False))
            pieces.append((max(appear, w["start"]), act_end, highlight_active))
            if act_end < c_end - 0.01:
                pieces.append((act_end, c_end, False))
            for pi, (s, e, active) in enumerate(pieces):
                if e - s < 0.01:
                    continue
                scale = hl_scale if active else 100
                col = (hl if w.get("hl") else act) if active else base_color
                if bg == "pill":
                    col = (style.get("pillText") or color) if active else color
                alpha = "&H00&" if active else fill_a  # hollow styles: only the spoken word is filled
                body = f"\\an5\\pos({x:.1f},{y:.1f}){font_tags(fam, size, bold, col, outline, oc, shadow, alpha)}{glow}"
                first = pi == 0
                if first and anim == "pop":
                    body += (f"\\fscx{scale * 0.5:.0f}\\fscy{scale * 0.5:.0f}\\alpha&HFF&"
                             f"\\t(0,70,\\fscx{scale * 1.12:.0f}\\fscy{scale * 1.12:.0f}\\alpha&H00&)"
                             f"\\t(70,150,\\fscx{scale:.0f}\\fscy{scale:.0f})")
                elif first and anim == "bounce":
                    body = body.replace(f"\\pos({x:.1f},{y:.1f})", f"\\move({x:.1f},{y + size * 0.55:.1f},{x:.1f},{y:.1f},0,130)")
                    body += (f"\\fscx{scale:.0f}\\fscy{scale * 0.7:.0f}\\alpha&HFF&\\t(0,60,\\alpha&H00&)"
                             f"\\t(0,130,\\fscy{scale * 1.12:.0f})\\t(130,230,\\fscy{scale:.0f})")
                elif first and anim == "slide":
                    body = body.replace(f"\\pos({x:.1f},{y:.1f})", f"\\move({x:.1f},{y + size * 0.45:.1f},{x:.1f},{y:.1f},0,160)")
                    body += f"\\fscx{scale:.0f}\\fscy{scale:.0f}\\fad(150,0)"
                elif first and anim == "zoom":  # lands from big
                    body += (f"\\fscx{scale * 1.7:.0f}\\fscy{scale * 1.7:.0f}\\alpha&HFF&\\t(0,60,\\alpha&H00&)"
                             f"\\t(0,170,0.6,\\fscx{scale:.0f}\\fscy{scale:.0f})")
                elif first and anim == "drop":  # falls in from above and squashes on landing
                    body = body.replace(f"\\pos({x:.1f},{y:.1f})", f"\\move({x:.1f},{y - size * 0.95:.1f},{x:.1f},{y:.1f},0,170)")
                    body += (f"\\fscx{scale:.0f}\\fscy{scale:.0f}\\fad(70,0)\\t(170,230,\\fscx{scale * 1.08:.0f}"
                             f"\\fscy{scale * 0.86:.0f})\\t(230,300,\\fscx{scale:.0f}\\fscy{scale:.0f})")
                elif first and anim == "rotate":  # tilted pop
                    body += (f"\\frz-14\\fscx{scale * 0.55:.0f}\\fscy{scale * 0.55:.0f}\\alpha&HFF&\\t(0,80,\\alpha&H00&)"
                             f"\\t(0,180,\\frz0\\fscx{scale:.0f}\\fscy{scale:.0f})")
                elif first and anim == "blur":  # comes into focus
                    body += f"\\fscx{scale:.0f}\\fscy{scale:.0f}\\blur12\\alpha&HFF&\\t(0,200,\\blur0\\alpha&H00&)"
                elif anim == "shake" and active:  # pops in, then wiggles while it is said
                    body += (f"\\fscx{scale:.0f}\\fscy{scale:.0f}" + ("\\alpha&HFF&\\t(0,50,\\alpha&H00&)" if first else "")
                             + "\\t(0,60,\\frz6)\\t(60,120,\\frz-6)\\t(120,180,\\frz4)\\t(180,240,\\frz0)")
                elif first and anim == "shake":
                    body += f"\\fscx{scale:.0f}\\fscy{scale:.0f}\\fad(80,0)"
                elif first and anim == "fade":
                    body += f"\\fscx{scale:.0f}\\fscy{scale:.0f}\\fad(160,0)"
                elif first and anim == "word" and k == 0:
                    body += f"\\fscx{scale:.0f}\\fscy{scale:.0f}\\fad(90,0)"
                elif active and not first and scale != 100:
                    body += f"\\fscx100\\fscy100\\t(0,80,\\fscx{scale:.0f}\\fscy{scale:.0f})"
                elif not active and pi > 0 and hl_scale != 100 and highlight_active:
                    body += f"\\fscx{hl_scale:.0f}\\fscy{hl_scale:.0f}\\t(0,80,\\fscx100\\fscy100)"
                else:
                    body += f"\\fscx{scale:.0f}\\fscy{scale:.0f}"
                doc.add(3, s, e, f"{{{body}}}{txt}")
                if bg == "pill" and active:
                    pw, ph = it["width"] + size * 0.42, size * 1.12
                    doc.add(1, s, e, f"{{\\an5\\pos({x:.1f},{y:.1f})\\bord0\\shad0\\1c{ass_color(style.get('bgColor') or act)}"
                                     f"\\1a{ass_alpha(style.get('bgOpacity', 1))}\\fscx90\\fscy90\\t(0,70,\\fscx100\\fscy100)"
                                     f"\\p1}}{rounded_rect(pw, ph, size * 0.3)}")


# ---------------------------------------------------------------- text graphics

# Easing for \t transitions (libass accel: <1 starts fast, >1 starts slow). Overshoot and spring add extra steps.
EASE = {"linear": 1.0, "ease-out": 0.45, "ease-in": 2.2, "ease-in-out": 1.0, "overshoot": 0.6, "spring": 0.6}

ANIM_IN_KINDS = ["fade", "pop", "slide", "rise", "drop", "bounce", "zoom", "spin", "flip", "wipe", "blur", "typewriter",
                 "cascade", "drawon", "none"]
ANIM_OUT_KINDS = ["fade", "slide", "shrink", "zoompast", "fall", "dissolve", "glitch", "pop", "none"]
LOOP_KINDS = ["none", "pulse", "float", "wiggle", "shake", "rotate", "blink", "glow", "shine", "ticker"]


def _anim_in(kind: str, x: float, y: float, d_ms: int, direction: str, dist: float, ease: str = "ease-out",
             box: tuple[float, float] = (400.0, 100.0)) -> tuple[str, str]:
    """Return (position tag, extra tags) for an entrance animation."""
    acc = EASE.get(ease, 0.45)
    dx, dy = {"left": (-dist, 0), "right": (dist, 0), "up": (0, dist), "down": (0, -dist)}.get(direction, (0, dist))
    pos = f"\\pos({x:.1f},{y:.1f})"
    settle = ""
    if ease in ("overshoot", "spring"):
        k = 1.12 if ease == "overshoot" else 1.07
        m = int(d_ms * 0.7)
        settle = f"\\t({m},{d_ms},\\fscx100\\fscy100)"
        if ease == "spring":
            settle = (f"\\t({m},{int(d_ms * 0.85)},\\fscx96\\fscy96)\\t({int(d_ms * 0.85)},{d_ms + 120},\\fscx100\\fscy100)")
    if kind == "slide":
        return f"\\move({x + dx * 2.5:.1f},{y + dy * 2.5:.1f},{x:.1f},{y:.1f},0,{d_ms})", f"\\fad({min(d_ms, 200)},0)"
    if kind == "rise":
        return f"\\move({x:.1f},{y + dist * 0.45:.1f},{x:.1f},{y:.1f},0,{d_ms})", f"\\fad({d_ms},0)"
    if kind == "drop":
        return (f"\\move({x:.1f},{y - dist * 2.2:.1f},{x:.1f},{y:.1f},0,{int(d_ms * 0.7)})",
                f"\\fad({min(d_ms, 150)},0)\\t({int(d_ms * .7)},{int(d_ms * .82)},\\fscy86\\fscx106)"
                f"\\t({int(d_ms * .82)},{d_ms},\\fscy100\\fscx100)")
    if kind == "pop":
        big = 118 if ease == "overshoot" else 112
        return pos, (f"\\fscx40\\fscy40\\alpha&HFF&\\t(0,{int(d_ms * 0.55)},{acc},\\fscx{big}\\fscy{big}\\alpha&H00&)"
                     f"\\t({int(d_ms * 0.55)},{d_ms},\\fscx100\\fscy100)")
    if kind == "bounce":
        return (f"\\move({x:.1f},{y + dist * 1.2:.1f},{x:.1f},{y:.1f},0,{int(d_ms * 0.6)})",
                f"\\alpha&HFF&\\t(0,{int(d_ms * 0.3)},\\alpha&H00&)\\fscy80\\t(0,{int(d_ms * 0.6)},\\fscy112)"
                f"\\t({int(d_ms * 0.6)},{int(d_ms * 0.8)},\\fscy94)\\t({int(d_ms * 0.8)},{d_ms},\\fscy100)")
    if kind == "zoom":   # starts huge and slams down to size
        return pos, f"\\fscx300\\fscy300\\alpha&HFF&\\t(0,{int(d_ms * 0.6)},0.35,\\fscx100\\fscy100\\alpha&H00&){settle}"
    if kind == "spin":
        return pos, (f"\\frz-300\\fscx20\\fscy20\\alpha&HFF&\\t(0,{d_ms},{acc},\\frz0\\fscx100\\fscy100\\alpha&H00&)"
                     + settle)
    if kind == "flip":   # turns over like a card
        return pos, f"\\fry90\\alpha&HFF&\\t(0,{d_ms},{acc},\\fry0\\alpha&H00&)"
    if kind == "wipe":   # uncovered from one side
        w, h = box
        x0, y0, y1 = x - w / 2 - 20, y - h / 2 - 20, y + h / 2 + 20
        return pos, f"\\clip({x0:.0f},{y0:.0f},{x0:.0f},{y1:.0f})\\t(0,{d_ms},{acc},\\clip({x0:.0f},{y0:.0f},{x0 + w + 40:.0f},{y1:.0f}))"
    if kind == "blur":
        return pos, f"\\blur18\\alpha&HFF&\\t(0,{d_ms},{acc},\\blur0\\alpha&H00&)"
    if kind in ("fade", "drawon", "cascade"):
        return pos, f"\\fad({d_ms},0)" if kind == "fade" else ""
    return pos, ""


def _anim_out(kind: str, dur_ms: int, d_ms: int, direction: str, dist: float) -> str:
    s = max(0, dur_ms - d_ms)
    if kind == "fade":
        return f"\\t({s},{dur_ms},\\alpha&HFF&)"
    if kind in ("pop", "shrink"):
        return f"\\t({s},{dur_ms},1.6,\\fscx0\\fscy0\\alpha&HFF&)"
    if kind == "zoompast":   # grows until it flies past the viewer
        return f"\\t({s},{dur_ms},2.0,\\fscx400\\fscy400\\alpha&HFF&)"
    if kind == "dissolve":   # breaks up and drifts off
        return f"\\t({s},{dur_ms},\\blur14\\fsp30\\alpha&HFF&)"
    if kind == "glitch":
        step = max(40, d_ms // 6)
        out = ""
        for k in range(6):
            a, b = s + k * step, s + (k + 1) * step
            out += f"\\t({a},{b},\\fax{0.35 if k % 2 else -0.35}\\alpha&H{'FF' if k % 2 else '40'}&)"
        return out + f"\\t({s + 6 * step},{s + 6 * step + 1},\\alpha&HFF&)"
    if kind in ("slide", "fall"):   # moves away (when the entrance did not use \\move) and fades
        tilt = "\\frz-25" if kind == "fall" else ""
        return f"\\t({s},{dur_ms},2.0,\\alpha&HFF&{tilt})"
    return ""


def _exit_move(kind: str, pos: str, x: float, y: float, dur_ms: int, d_ms: int, direction: str, W: float, H: float) -> str:
    """Slide out / fall away need a \\move in the exit window; only possible if the entrance did not move."""
    if kind not in ("slide", "fall") or "\\move" in pos:
        return pos
    s = max(0, dur_ms - d_ms)
    if kind == "fall":
        return f"\\move({x:.1f},{y:.1f},{x + W * 0.05:.1f},{y + H * 0.45:.1f},{s},{dur_ms})"
    dx, dy = {"left": (-W, 0), "right": (W, 0), "up": (0, -H * 0.4), "down": (0, H * 0.4)}.get(direction, (W, 0))
    return f"\\move({x:.1f},{y:.1f},{x + dx:.1f},{y + dy:.1f},{s},{dur_ms})"


def _emphasis(kind: str, dur_ms: int, start_ms: int, accent: str = "#FFD400") -> str:
    out = ""
    if kind == "pulse":
        t = start_ms
        while t + 800 < dur_ms:
            out += f"\\t({t},{t + 400},\\fscx108\\fscy108)\\t({t + 400},{t + 800},\\fscx100\\fscy100)"
            t += 800
    elif kind == "wiggle":
        t, sgn = start_ms, 1
        while t + 250 < dur_ms:
            out += f"\\t({t},{t + 250},\\frz{3 * sgn})"
            t += 250
            sgn = -sgn
    elif kind == "shake":   # fast side to side (a tilt around a far-away origin moves it sideways)
        t, sgn = start_ms, 1
        while t + 60 < dur_ms:
            out += f"\\t({t},{t + 60},\\frz{0.6 * sgn:.1f})"
            t += 60
            sgn = -sgn
    elif kind == "rotate":
        t, a = start_ms, 0
        while t + 1500 <= dur_ms:
            a += 360
            out += f"\\t({t},{t + 1500},\\frz{a})"
            t += 1500
    elif kind == "blink":
        t, on = start_ms, False
        while t + 450 < dur_ms:
            out += f"\\t({t},{t + 1},\\alpha&H{'00' if on else 'FF'}&)"
            t += 450
            on = not on
    elif kind == "glow":
        t = start_ms
        c = ass_color(accent)
        out += f"\\3c{c}"
        while t + 1000 < dur_ms:
            out += f"\\t({t},{t + 500},\\bord10\\blur6)\\t({t + 500},{t + 1000},\\bord4\\blur1)"
            t += 1000
    return out


def _cascade(raw: str, d_ms: int, ease: str) -> str:
    """Letters arrive one after another in a wave (inline tags per letter)."""
    n = max(1, len(raw))
    step = min(60, max(18, d_ms // n))
    out = ""
    for i, ch in enumerate(raw):
        a = i * step
        out += (f"{{\\alpha&HFF&\\fscy40\\t({a},{a + 220},{EASE.get(ease, 0.45)},\\alpha&H00&\\fscy100)}}"
                + esc(ch))
    return out


def text_events(doc: AssDoc, project: dict, faces: FaceLookup | None) -> None:
    W, H = doc.W, doc.H
    items = sorted(project["tracks"]["text"]["items"], key=lambda i: i.get("layer", 0))
    for it in items:
        s, dur = float(it["start"]), max(0.1, float(it["duration"]))
        e = s + dur
        dur_ms = int(dur * 1000)
        d_ms = int(max(0.05, float(it.get("animDuration") or 0.4)) * 1000)
        typ = it.get("type", "title")
        size = float(it.get("size") or 80)
        fam = font_for(it.get("text", ""), it.get("font") or "Montserrat")
        bold = bool(it.get("bold", True))
        x, y = float(it.get("x", 0.5)) * W, float(it.get("y", 0.3)) * H
        if it.get("anchor") == "face" and faces:
            p = faces.above_head(s, e)
            if p:
                x, y = p[0], p[1] - size * 0.2
        layer = 10 + int(it.get("layer") or 0) * 3
        text = esc(it.get("text", ""))
        sub = esc(it.get("subtext", ""))
        color, accent = it.get("color") or "#FFFFFF", it.get("accent") or "#FFD400"
        outline, shadow = float(it.get("outline") or 0), float(it.get("shadow") or 0)
        ain, aout = it.get("animIn", "pop"), it.get("animOut", "fade")
        direction = it.get("direction", "up")
        out_tags = _anim_out(aout, dur_ms, min(d_ms, 350), direction, size)
        emph = _emphasis(it.get("emphasis", "none"), dur_ms - min(d_ms, 350), d_ms)
        tw = max(text_width(l, fam, size, bold) for l in (it.get("text") or " ").split("\n"))
        nlines = max(1, len((it.get("text") or "").split("\n")))
        th = size * 1.15 * nlines
        bgc, bga = it.get("bgColor") or "#000000", ass_alpha(float(it.get("bgOpacity", 0.6)))

        if typ in ("intro", "outro"):
            fade_in = 0 if typ == "intro" else d_ms
            doc.add(layer, s, e, f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c{ass_color(bgc)}\\1a&H00&"
                                 f"\\fad({fade_in},{min(400, d_ms)})\\p1}}m 0 0 l {W} 0 l {W} {H} l 0 {H}")
            pos, tin = _anim_in(ain if ain != "none" else "fade", W / 2, H * 0.46, d_ms, direction, size)
            doc.add(layer + 1, s + 0.1, e, f"{{\\an5{pos}{font_tags(fam, size * 1.1, bold, color, outline, '#000000', 0)}"
                                           f"{tin}{out_tags}}}{text}")
            if sub:
                doc.add(layer + 1, s + 0.35, e, f"{{\\an5\\pos({W / 2:.1f},{H * 0.46 + size * 1.25:.1f})"
                                                f"{font_tags(fam, size * 0.5, False, accent, 0, '#000000', 0)}"
                                                f"\\fad(300,0){out_tags}}}{sub}")
            bar_w = min(W * 0.5, tw * 0.6)
            doc.add(layer + 1, s + 0.25, e, f"{{\\an5\\pos({W / 2:.1f},{H * 0.46 - size * 0.95:.1f})\\bord0\\shad0"
                                            f"\\1c{ass_color(accent)}\\fscx0\\t(0,{d_ms},\\fscx100){out_tags}\\p1}}"
                                            f"m 0 0 l {bar_w:.0f} 0 l {bar_w:.0f} 10 l 0 10")
            continue

        if typ == "lowerThird":
            lx, ly = float(it.get("x", 0.06)) * W, float(it.get("y", 0.8)) * H
            if it.get("x", 0.5) == 0.5:
                lx = 0.06 * W
            subsize = size * 0.55
            sw = text_width(it.get("subtext") or "", fam, subsize, False)
            box_w = max(tw, sw) + size * 0.9
            box_h = size * 1.25 + (subsize * 1.3 if sub else 0)
            doc.add(layer, s, e, f"{{\\an7\\pos({lx:.1f},{ly - size * 0.7:.1f})\\bord0\\shad0\\1c{ass_color(bgc)}\\1a{bga}"
                                 f"\\fscx0\\t(0,{d_ms},0.5,\\fscx100){_anim_out('fade', dur_ms, 300, '', 0)}\\p1}}"
                                 f"{rounded_rect(box_w, box_h, 10)}")
            doc.add(layer + 1, s, e, f"{{\\an7\\pos({lx:.1f},{ly - size * 0.7:.1f})\\bord0\\shad0\\1c{ass_color(accent)}"
                                     f"\\fscy0\\t(0,{int(d_ms * 0.6)},\\fscy100){_anim_out('fade', dur_ms, 300, '', 0)}\\p1}}"
                                     f"m 0 0 l 12 0 l 12 {box_h:.0f} l 0 {box_h:.0f}")
            tx = lx + size * 0.45
            doc.add(layer + 2, s + d_ms / 2000, e,
                    f"{{\\an4\\move({tx - 40:.1f},{ly:.1f},{tx:.1f},{ly:.1f},0,{d_ms})\\fad({d_ms},0)"
                    f"{font_tags(fam, size, bold, color, outline, '#000000', shadow)}{out_tags}}}{text}")
            if sub:
                doc.add(layer + 2, s + d_ms / 1000, e,
                        f"{{\\an4\\pos({tx:.1f},{ly + size * 0.9:.1f})\\fad({d_ms},0)"
                        f"{font_tags(fam, subsize, False, accent, 0, '#000000', 0)}{out_tags}}}{sub}")
            continue

        ease = it.get("easing") or "ease-out"
        pos, tin = _anim_in(ain, x, y, d_ms, direction, size * 0.8, ease, (tw, th))
        pos = _exit_move(aout, pos, x, y, dur_ms, min(d_ms, 450), direction, W, H)
        emph = _emphasis(it.get("emphasis", "none"), dur_ms - min(d_ms, 350), d_ms, accent)
        if it.get("emphasis") == "ticker":   # text runs sideways across the screen, again and again
            span_px = W + tw
            loop_s = max(2.5, span_px / (W * 0.45))
            t0 = s
            while t0 < e - 0.05:
                t1 = min(e, t0 + loop_s)
                ms = int((t1 - t0) * 1000)
                doc.add(layer + 1, t0, t1, f"{{\\an5\\move({W + tw / 2:.1f},{y:.1f},{W + tw / 2 - span_px * (t1 - t0) / loop_s:.1f},{y:.1f},0,{ms})"
                                         f"{font_tags(fam, size, bold, color, outline, '#000000', shadow)}}}{text}")
                t0 = t1
            continue
        drift = ""
        if typ == "keyword" or it.get("emphasis") == "float":
            # gentle upward float for the whole time on screen
            if "\\move" not in pos:
                pos = f"\\move({x:.1f},{y:.1f},{x:.1f},{y - size * 0.35:.1f},0,{dur_ms})"
        has_bg = it.get("bg", "none") != "none" or typ in ("popup", "callout", "keyword")
        if has_bg and it.get("bg") != "none" or typ in ("popup", "callout"):
            pad_x, pad_y = size * 0.45, size * 0.25
            bw, bh = tw + pad_x * 2, th + pad_y * 2
            radius = bh / 2 if (it.get("bg") == "pill" or typ == "popup") else size * 0.25
            if it.get("bg") == "bar":
                radius = 0
            shape = rounded_rect(bw, bh, radius)
            if typ == "callout":
                tail_x = bw / 2
                shape += f" m {tail_x - 24:.1f} {bh - 1:.1f} l {tail_x + 24:.1f} {bh - 1:.1f} l {tail_x:.1f} {bh + 34:.1f}"
            fill = bgc if typ != "popup" or it.get("bgColor") else accent
            bpos = pos.replace(f"{x:.1f},{y:.1f}", f"{x - bw / 2:.1f},{y - bh / 2:.1f}")
            if "\\move" in pos:
                parts = pos[6:-1].split(",")
                x1, y1, x2, y2 = (float(v) for v in parts[:4])
                rest = ",".join(parts[4:])
                bpos = f"\\move({x1 - bw / 2:.1f},{y1 - bh / 2:.1f},{x2 - bw / 2:.1f},{y2 - bh / 2:.1f},{rest})"
            doc.add(layer, s, e, f"{{\\an7{bpos}\\org({x:.1f},{y:.1f})\\bord0\\shad{shadow:.0f}\\4a&H90&"
                                 f"\\1c{ass_color(fill)}\\1a{bga if typ != 'popup' else '&H00&'}{tin}{emph}{out_tags}\\p1}}{shape}")
        if typ == "keyword":
            color = it.get("color") or accent
        tags = f"\\an5{pos}\\org({x:.1f},{y:.1f}){font_tags(fam, size, bold, color, outline, '#000000', shadow)}{tin}{emph}{out_tags}"
        if ain == "drawon":   # an underline draws itself under the text
            uw = tw * 1.04
            doc.add(layer, s, e, f"{{\\an7\\pos({x - uw / 2:.1f},{y + th / 2 + size * 0.08:.1f})\\bord0\\shad0\\1c{ass_color(accent)}"
                                 f"\\fscx0\\t(0,{d_ms},0.5,\\fscx100){out_tags}\\p1}}m 0 0 l {uw:.0f} 0 l {uw:.0f} {max(6, size * 0.1):.0f} l 0 {max(6, size * 0.1):.0f}")
            tags = tags.replace("\\fad(", "\\fad(") + f"\\fad({min(d_ms, 300)},0)"
        if it.get("emphasis") == "shine":   # a band of light passes across, every 1.6 s
            x0, y0, y1 = x - tw / 2 - 40, y - th / 2 - 10, y + th / 2 + 10
            t, k = d_ms, 0
            while t + 700 < dur_ms and k < 20:
                doc.add(layer + 2, s + t / 1000, s + (t + 700) / 1000,
                        f"{{\\an5\\pos({x:.1f},{y:.1f}){font_tags(fam, size, bold, '#FFFFFF', 0, '#000000', 0)}\\1a&H30&"
                        f"\\clip({x0:.0f},{y0:.0f},{x0 + 30:.0f},{y1:.0f})\\t(0,700,\\clip({x0 + tw + 50:.0f},{y0:.0f},{x0 + tw + 80:.0f},{y1:.0f}))}}{text}")
                t += 1600
                k += 1
        if ain == "cascade":
            body = _cascade(it.get("text") or "", d_ms, ease)
            doc.add(layer + 1, s, e, f"{{{tags}}}{body}")
            continue
        if ain == "typewriter":
            raw = it.get("text") or ""
            n = len(raw)
            step = min(0.08, max(0.02, (d_ms / 1000) / max(1, n)))
            for i in range(1, n + 1):
                st = s + (i - 1) * step
                en = s + i * step if i < n else e
                vis, hid = esc(raw[:i]), esc(raw[i:])
                body = f"\\an5\\pos({x:.1f},{y:.1f}){font_tags(fam, size, bold, color, outline, '#000000', shadow)}"
                if i == n:
                    body += emph + out_tags.replace(f"({max(0, dur_ms - min(d_ms, 350))}", f"({max(0, int((e - st) * 1000) - 300)}")
                doc.add(layer + 1, st, en, f"{{{body}}}{vis}{{\\alpha&HFF&}}{hid}")
            continue
        body = text
        if sub:
            body += f"\\N{{\\fs{size * 0.5:.0f}\\b0\\1c{ass_color(accent)}}}{sub}"
        doc.add(layer + 1, s, e, f"{{{tags}}}{body}")


def sticker_events(doc: AssDoc, project: dict) -> None:
    W, H = doc.W, doc.H
    for it in project["tracks"]["stickers"]["items"]:
        s, dur = float(it["start"]), max(0.1, float(it["duration"]))
        e = s + dur
        dur_ms = int(dur * 1000)
        d_ms = int(max(0.05, float(it.get("animDuration") or 0.35)) * 1000)
        shape = SHAPES.get(it.get("shape"), SHAPES["arrow"])
        size = float(it.get("size") or 160)
        sc = size  # shapes are 100 units; \fscx in percent → size px
        x, y = float(it.get("x", 0.5)) * W, float(it.get("y", 0.5)) * H
        rot = float(it.get("rotation") or 0)
        if it.get("shape") == "pointer" and not rot:
            rot = -90  # pointing down by default (ASS rotation is counter-clockwise)
        anim = it.get("anim", "pop")
        layer = 30 + int(it.get("layer") or 0)
        base = (f"\\an5\\org({x:.1f},{y:.1f})\\frz{rot:.1f}\\bord{max(2, size / 40):.1f}\\shad0"
                f"\\1c{ass_color(it.get('color'))}\\3c{ass_color(it.get('outline') or '#000000')}")
        scale = f"\\fscx{sc:.0f}\\fscy{sc:.0f}"
        pos = f"\\pos({x:.1f},{y:.1f})"
        extra = ""
        if anim == "pop":
            extra = (f"\\fscx{sc * 0.3:.0f}\\fscy{sc * 0.3:.0f}\\alpha&HFF&\\t(0,{int(d_ms * .6)},\\fscx{sc * 1.15:.0f}"
                     f"\\fscy{sc * 1.15:.0f}\\alpha&H00&)\\t({int(d_ms * .6)},{d_ms},{scale})")
            scale = ""
        elif anim == "bounce":
            pos = f"\\move({x:.1f},{y - size:.1f},{x:.1f},{y:.1f},0,{int(d_ms * 0.7)})"
            extra = f"\\t({int(d_ms * .7)},{int(d_ms * .85)},\\fscy{sc * 0.8:.0f})\\t({int(d_ms * .85)},{d_ms},\\fscy{sc:.0f})"
        elif anim == "slide":
            dx, dy = {"left": (-W * 0.4, 0), "right": (W * 0.4, 0), "up": (0, H * 0.25), "down": (0, -H * 0.25)}.get(
                it.get("direction", "left"), (-W * 0.4, 0))
            pos = f"\\move({x + dx:.1f},{y + dy:.1f},{x:.1f},{y:.1f},0,{d_ms})"
        elif anim == "fade":
            extra = f"\\fad({d_ms},0)"
        elif anim == "spin":
            extra = f"\\alpha&HFF&\\t(0,{d_ms},\\alpha&H00&)\\frz{rot - 360:.1f}\\t(0,{d_ms},\\frz{rot:.1f})"
        elif anim == "drop":
            pos = f"\\move({x:.1f},{y - size * 1.6:.1f},{x:.1f},{y:.1f},0,{int(d_ms * 0.7)})"
            extra = f"\\t({int(d_ms * .7)},{int(d_ms * .85)},\\fscy{sc * 0.82:.0f})\\t({int(d_ms * .85)},{d_ms},\\fscy{sc:.0f})"
        elif anim == "zoom":
            extra = f"\\fscx{sc * 3:.0f}\\fscy{sc * 3:.0f}\\alpha&HFF&\\t(0,{d_ms},0.35,{scale}\\alpha&H00&)"
            scale = ""
        elif anim == "flip":
            extra = f"\\fry90\\t(0,{d_ms},0.5,\\fry0)"
        elif anim == "float":
            pos = f"\\move({x:.1f},{y:.1f},{x:.1f},{y - size * 0.25:.1f},0,{dur_ms})"
            extra = f"\\fad({min(d_ms, 250)},0)"
        elif anim in ("wiggle", "shake", "rotate", "blink"):
            extra = f"\\fad({min(d_ms, 200)},0)" + _emphasis(anim, dur_ms - 200, d_ms).replace("\\frz", "\\frz" if anim == "rotate" else "\\frz")
            if anim in ("wiggle", "shake"):   # around the sticker's own rotation
                extra = re.sub(r"\\frz(-?[\d.]+)", lambda m: f"\\frz{rot + float(m.group(1)) * (1 if anim == 'wiggle' else 4):.1f}", extra)
        if anim == "pulse":
            t = 0
            while t + 600 < dur_ms:
                extra += f"\\t({t},{t + 300},\\fscx{sc * 1.15:.0f}\\fscy{sc * 1.15:.0f})\\t({t + 300},{t + 600},{scale})"
                t += 600
        if anim == "point":
            # nudge back and forth along the pointing direction, in short cycles
            a = math.radians(-rot)
            dx, dy = math.cos(a) * size * 0.18, math.sin(a) * size * 0.18
            t, cyc = s, 0.5
            first = True
            while t < e - 0.01:
                t2 = min(e, t + cyc)
                fwd = int(cyc * 500)
                tags = f"{base}{scale}\\move({x - dx:.1f},{y - dy:.1f},{x + dx:.1f},{y + dy:.1f},0,{fwd})"
                if first:
                    tags += f"\\fad({min(d_ms, 200)},0)"
                    first = False
                doc.add(layer, t, t2, f"{{{tags}\\p1}}{shape}")
                t = t2
            continue
        out = f"\\t({max(0, dur_ms - 200)},{dur_ms},\\alpha&HFF&)"
        doc.add(layer, s, e, f"{{{base}{pos}{scale}{extra}{out}\\p1}}{shape}")


def build_ass(project: dict, base_w: int, base_h: int, placed: list[Placed] | None = None) -> str:
    placed = placed if placed is not None else layout(project)
    doc = AssDoc(base_w, base_h)
    tracks = project["tracks"]
    if not tracks.get("text", {}).get("hidden"):
        faces = FaceLookup(project, placed, base_w, base_h)
        text_events(doc, project, faces)
    if not tracks.get("stickers", {}).get("hidden"):
        sticker_events(doc, project)
    caption_events(doc, project, placed)
    return doc.render()
