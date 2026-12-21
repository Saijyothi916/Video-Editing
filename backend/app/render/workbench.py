"""MySQL-Workbench-style screen for split-screen SQL Reels, drawn in code.

It is not a screen recording: the window, toolbar, editor, result grid and output log
are drawn frame by frame (Pillow, with raqm text shaping for Telugu) so every query
keystroke, highlight and result row lands exactly on the spoken word.

Layout (1080×1920 design space; other sizes are scaled):
  top 40%      the talking-head video (clip transform "panel")
  bottom 60%   this Workbench window, edge to edge; grows to `grow` (65%) while
               keywords are explained, slides away at the outro.

Timeline of a Reel (all times are resolved by assistant/sql_reel.py and stored in
source seconds of the recording, so later cuts keep everything in sync):
  question card (from frame 0, the thumbnail) → tables appear when named → columns
  highlighted when spoken → query typed in sync with speech → explanation zoom with
  highlight boxes + short labels → cursor clicks Execute → result rows appear one by one
  → challenge card → outro: panel slides away, face full screen, follow card.

The renderer is a pure function of (spec, time): `frame(t)`. `bake()` renders a whole
range to an alpha video for the FFmpeg graph; identical consecutive frames are drawn once.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..captions.fonts import FONTS, FONTS_DIR, is_telugu
from ..config import FFMPEG
from ..schema import DEFAULT_WORKBENCH
from .timeline import layout, total_duration

W0, H0 = 1080, 1920
AMBER = (255, 178, 36)
BG = (30, 31, 36)
BAR = (43, 45, 51)
TOOL = (37, 39, 44)
GUTTER = (27, 28, 32)
GRID_HEAD = (51, 54, 61)
GRID_LINE = (60, 63, 70)
TEXT = (230, 230, 233)
MUTED = (150, 155, 166)
GREEN = (52, 199, 89)
RED = (255, 95, 87)
KEYWORDS = {"SELECT", "FROM", "WHERE", "GROUP", "BY", "ORDER", "HAVING", "JOIN", "INNER", "LEFT", "RIGHT",
            "FULL", "OUTER", "ON", "AS", "AND", "OR", "NOT", "IN", "IS", "NULL", "LIMIT", "DISTINCT", "UNION",
            "ALL", "CASE", "WHEN", "THEN", "ELSE", "END", "ASC", "DESC", "LIKE", "BETWEEN", "WITH", "OVER",
            "PARTITION", "CROSS", "EXISTS"}
FUNCS = {"SUM", "COUNT", "AVG", "MIN", "MAX", "ROUND", "COALESCE", "UPPER", "LOWER", "LENGTH", "RANK",
         "ROW_NUMBER", "DENSE_RANK", "NOW", "DATE", "YEAR", "MONTH", "CONCAT", "IFNULL"}
FUNC_COL = (127, 212, 255)
STR_COL = (156, 220, 139)
NUM_COL = (181, 206, 168)
PUNCT_COL = (160, 164, 173)



def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp(a: float, b: float, k: float) -> float:
    return a + (b - a) * k


def ramp(t: float, start: float | None, dur: float = 0.3) -> float:
    """0 before start, eased 0→1 over dur, 1 after."""
    if start is None:
        return 0.0
    return ease((t - start) / dur) if dur > 0 else float(t >= start)


@functools.lru_cache(maxsize=256)
def font(family: str, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    reg, bld = FONTS.get(family, FONTS["Inter"])
    path = FONTS_DIR / (bld if bold and bld else reg)
    return ImageFont.truetype(str(path), max(6, int(size)), layout_engine=ImageFont.Layout.RAQM)


def _family_for(word: str, family: str) -> str:
    if is_telugu(word):
        return "Noto Sans Telugu Black" if family == "Inter Black" else "Noto Sans Telugu"
    return family


def wrap_rich(text: str, family: str, size: int, width: float, bold: bool = False) -> list[list[tuple[str, str]]]:
    """Word-wrap text; each word carries its own font family (Latin / Telugu)."""
    lines: list[list[tuple[str, str]]] = []
    for para in (text or "").split("\n"):
        cur: list[tuple[str, str]] = []
        cur_w = 0.0
        for word in para.split():
            fam = _family_for(word, family)
            w = font(fam, size, bold).getlength(word)
            sp = font(family, size, bold).getlength(" ")
            if cur and cur_w + sp + w > width:
                lines.append(cur)
                cur, cur_w = [], 0.0
            cur.append((word, fam))
            cur_w += (sp if len(cur) > 1 else 0) + w
        lines.append(cur)
    return lines


def rich_width(line: list[tuple[str, str]], family: str, size: int, bold: bool = False) -> float:
    sp = font(family, size, bold).getlength(" ")
    return sum(font(f, size, bold).getlength(w) for w, f in line) + sp * max(0, len(line) - 1)


def fit_text(text: str, family: str, width: float, height: float, smax: int, smin: int, lh: float = 1.12,
             bold: bool = False) -> tuple[int, list]:
    for size in range(smax, smin - 1, -2):
        lines = wrap_rich(text, family, size, width, bold)
        if len(lines) * size * lh <= height and all(rich_width(ln, family, size, bold) <= width for ln in lines):
            return size, lines
    return smin, wrap_rich(text, family, smin, width, bold)


def draw_rich(d: ImageDraw.ImageDraw, lines, family: str, size: int, x: float, y: float, fill, lh: float = 1.12,
              align: str = "left", width: float = 0, bold: bool = False) -> float:
    sp = font(family, size, bold).getlength(" ")
    for ln in lines:
        lw = rich_width(ln, family, size, bold)
        cx = x + (width - lw) / 2 if align == "center" else x
        for w, fam in ln:
            d.text((cx, y), w, font=font(fam, size, bold), fill=fill)
            cx += font(fam, size, bold).getlength(w) + sp
        y += size * lh
    return y


def sql_tokens(q: str) -> list[tuple[str, tuple]]:
    """Split SQL into (text, colour) pieces, keeping every character (spaces, newlines)."""
    out = []
    for m in re.finditer(r"'[^']*'?|\"[^\"]*\"?|\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|\s+|.", q):
        s = m.group(0)
        up = s.upper()
        if s[0] in "'\"":
            col = STR_COL
        elif s[0].isdigit():
            col = NUM_COL
        elif up in KEYWORDS:
            col = AMBER
        elif up in FUNCS:
            col = FUNC_COL
        elif s[0].isalpha() or s[0] == "_":
            col = TEXT
        else:
            col = PUNCT_COL
        out.append((s, col))
    return out


def _alpha(c, a: float):
    return (*c[:3], int(max(0, min(1, a)) * 255))


class Workbench:
    """Renders the Workbench overlay for one project at any timeline time."""

    def __init__(self, project: dict, events: dict | None = None):
        spec = {**DEFAULT_WORKBENCH, **(project.get("workbench") or {})}
        self.spec = spec
        self.ev = events if events is not None else resolve_events(project)
        self.total = total_duration(project)
        q = spec.get("query") or ""
        self.query = q
        self.qtokens = sql_tokens(q)
        self.qlines = q.split("\n") if q else []
        res = spec.get("result") or {}
        self.result = res if res.get("columns") else None

    def code_size(self, zoom: float) -> int:
        """40 px code (44 when zoomed), smaller if the longest line would not fit the width."""
        longest = max((len(x) for x in self.qlines), default=1)
        fit = (W0 - 100 - 24) / (max(1, longest) * font("JetBrains Mono", 100).getlength("M") / 100)
        return int(max(24, min(40 * zoom, fit)))

    # ------------------------------------------------------------------ state
    def state(self, t: float) -> tuple:
        e = self.ev
        sp = self.spec
        q = lambda v: round(v * 24) / 24  # noqa: E731 – quantise animation progress
        card = 1.0 - ramp(t, e.get("card_end"), 0.35)
        tables = tuple(q(ramp(t, at, 0.35)) for at in e.get("tables", []))
        typed = self.typed(t)
        typing = e.get("type_start") is not None and e["type_start"] <= t < (e.get("type_end") or 0) + 0.4
        caret = typing and (int(t * 2.4) % 2 == 0 or typed < len(self.query))
        grow = 0.0
        for s, en in e.get("grow", []):
            grow = max(grow, min(ramp(t, s, 0.4), 1.0 - ramp(t, en, 0.4)))
        hls = tuple((i, q(min(ramp(t, h["start"], 0.2), 1.0 - ramp(t, h["end"], 0.2))))
                    for i, h in enumerate(e.get("highlights", [])) if h["start"] - 0.01 <= t < h["end"] + 0.21)
        ex = e.get("execute")
        cursor = None
        pressed = False
        rows = -1
        if ex is not None and self.result:
            if ex - 0.75 <= t < ex + 0.6:
                cursor = q(ease((t - (ex - 0.75)) / 0.6))
            pressed = ex <= t < ex + 0.18
            if t >= ex + 0.15:
                rows = min(len(self.result["rows"]), int((t - ex - 0.15) / 0.22) + 1)
        log = ex is not None and t >= ex + 0.1
        chal = q(ramp(t, e.get("challenge"), 0.35)) if sp.get("challenge") else 0.0
        outro = q(ramp(t, e.get("outro"), 0.5))
        follow = q(ramp(t, (e.get("outro") or 1e9) + 0.35, 0.4))
        return (q(card), tables, typed, caret, q(grow), hls, cursor, pressed, rows, log, chal, outro, follow)

    def typed(self, t: float) -> int:
        e = self.ev
        n = len(self.query)
        ts, te = e.get("type_start"), e.get("type_end")
        if ts is None or not n:
            return n if ts is None and e.get("execute") is not None and t >= e["execute"] else 0
        if t <= ts:
            return 0
        if t >= te:
            return n
        keys = sorted([(0, ts)] + [tuple(k) for k in e.get("keys", [])] + [(n, te)], key=lambda k: k[1])
        for (c0, t0), (c1, t1) in zip(keys, keys[1:]):
            if t0 <= t < t1:
                return int(c0 + (c1 - c0) * (t - t0) / max(1e-3, t1 - t0))
        return n

    # ------------------------------------------------------------------ drawing
    def frame(self, t: float, W: int = W0, H: int = H0) -> Image.Image:
        img = self.draw(self.state(t))
        return img if (W, H) == (W0, H0) else img.resize((W, H), Image.LANCZOS)

    def draw(self, st: tuple) -> Image.Image:  # noqa: C901 – one screen, drawn top to bottom
        card, tables, typed, caret, grow, hls, cursor, pressed, rows, log, chal, outro, follow = st
        sp = self.spec
        img = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
        top0 = H0 * float(sp["split"])
        top = lerp(top0, H0 * (1 - float(sp["grow"])), grow)
        slide = int((H0 - top + 40) * outro)  # outro: the whole window slides down and away
        if slide < H0 - top:
            img = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            self._window(d, top, pressed)
            y_ed = top + 64 + 58 + 44
            zoom = lerp(1.0, 1.18, grow)
            code_size = self.code_size(zoom)
            lh = code_size * 1.45
            n_lines = max(3, len(self.qlines))
            has_labels = any(h.get("kind") == "keyword" and h.get("label") for h in self.ev.get("highlights", []))
            # a row under the code for keyword labels, opened while explaining (the window has grown)
            ed_h = n_lines * lh + 30 + (66 * grow if has_labels else 0)
            grid_top = y_ed + ed_h
            grid_bottom = H0 - 150 - 200  # caption band (200 px) above the output log (150 px)
            self._editor(img, d, y_ed, ed_h, code_size, typed, caret, hls)
            content = (top + 64 + 58, grid_bottom)
            if rows >= 0:
                self._result(img, d, grid_top, grid_bottom, rows, zoom)
            else:
                self._tables(img, d, grid_top, grid_bottom, tables, hls, zoom)
            self._output(d, log)
            if card > 0:
                self._card(img, content, card)
            if chal > 0:
                self._challenge(img, content, chal)
            if cursor is not None:
                self._cursor(img, top, y_ed, typed, code_size, cursor)
            if slide:
                moved = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
                moved.alpha_composite(img.crop((0, 0, W0, H0 - slide)), (0, slide))
                img = moved
        if follow > 0:
            self._follow(img, follow)
        return img

    def _window(self, d, top: float, pressed: bool):
        d.rectangle([0, top, W0, H0], fill=BG)
        d.rectangle([0, top, W0, top + 64], fill=BAR)
        for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
            cx = 36 + i * 32
            d.ellipse([cx - 10, top + 22, cx + 10, top + 42], fill=c)
        d.text((140, top + 18), self.spec.get("title") or "MySQL Workbench", font=font("Inter", 28, True), fill=(201, 204, 211))
        y = top + 64
        d.rectangle([0, y, W0, y + 58], fill=TOOL)
        for i in range(5):  # toolbar icons
            x = 28 + i * 58
            if i == 2:
                self._bolt(d, x, y + 12, 34, AMBER)
            else:
                d.rounded_rectangle([x, y + 15, x + 30, y + 43], 5, outline=(120, 125, 135), width=3)
        bx0, by0 = W0 - 250, y + 9
        d.rounded_rectangle([bx0, by0, W0 - 24, by0 + 40], 8,
                            fill=(255, 178, 36) if pressed else (58, 61, 69), outline=AMBER, width=2)
        self._bolt(d, bx0 + 14, by0 + 5, 30, (20, 20, 20) if pressed else AMBER)
        d.text((bx0 + 52, by0 + 5), "Execute", font=font("Inter", 26, True), fill=(20, 20, 20) if pressed else TEXT)
        y += 58
        d.rectangle([0, y, W0, y + 44], fill=TOOL)
        d.rectangle([16, y + 6, 230, y + 44], fill=BG)
        d.text((36, y + 12), "Query 1", font=font("Inter", 24, True), fill=TEXT)
        self.exec_btn = (bx0 + 110, by0 + 22)

    @staticmethod
    def _bolt(d, x, y, s, col):
        pts = [(0.55, 0), (0.1, 0.55), (0.45, 0.55), (0.3, 1), (0.9, 0.38), (0.52, 0.38), (0.75, 0)]
        d.polygon([(x + px * s * 0.8, y + py * s) for px, py in pts], fill=col)

    def _editor(self, img, d, y0: float, h: float, size: int, typed: int, caret: bool, hls):
        d.rectangle([0, y0, 78, y0 + h], fill=GUTTER)
        f = font("JetBrains Mono", size)
        fb = font("JetBrains Mono", size, True)
        cw = f.getlength("M")
        lh = size * 1.45
        for i in range(max(3, len(self.qlines))):
            d.text((20, y0 + 14 + i * lh + size * 0.08), f"{i + 1:>2}", font=font("JetBrains Mono", int(size * 0.7)), fill=(107, 111, 120))
        x0 = 100
        line, col, n = 0, 0, 0
        self.char_xy: list[tuple[float, float]] = []
        for tok, colour in self.qtokens:
            for ch in tok:
                self.char_xy.append((x0 + col * cw, y0 + 14 + line * lh))
                if ch == "\n":
                    line, col = line + 1, 0
                else:
                    col += 1
        self.char_xy.append((x0 + col * cw, y0 + 14 + line * lh))
        # keyword highlight boxes (behind the text)
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        labels = []
        for i, a in hls:
            h = self.ev["highlights"][i]
            if h.get("kind") != "keyword" or a <= 0:
                continue
            s, e = h.get("chars", [0, 0])
            if e > typed or e <= s:
                continue
            (xa, ya), (xb, _) = self.char_xy[s], self.char_xy[e]
            if xb <= xa:
                xb = xa + (e - s) * cw
            box = [xa - 8, ya - 4, xb + 8, ya + size * 1.25]
            od.rounded_rectangle(box, 10, fill=_alpha(AMBER, 0.2 * a), outline=_alpha(AMBER, a), width=4)
            if h.get("label"):
                labels.append((box, h["label"], a))
        img.alpha_composite(overlay)
        d = ImageDraw.Draw(img)
        n = 0
        for tok, colour in self.qtokens:
            if n >= typed:
                break
            piece = tok[: max(0, typed - n)]
            for ch in piece:
                if ch != "\n" and not ch.isspace():
                    x, y = self.char_xy[n]
                    d.text((x, y), ch, font=fb if colour == AMBER else f, fill=colour)
                n += 1
        if caret:
            x, y = self.char_xy[min(typed, len(self.char_xy) - 1)]
            d.rectangle([x + 1, y + 2, x + 5, y + size * 1.2], fill=TEXT)
        for box, text, a in labels:
            self._pill(img, text, box[0], box[3] + 10, a)

    def _pill(self, img, text: str, x: float, y: float, a: float):
        f = font("Inter Black", 30)
        tw = f.getlength(text)
        x = max(16, min(W0 - tw - 52, x))
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle([x, y, x + tw + 36, y + 50], 25, fill=_alpha(AMBER, a))
        ld.text((x + 18, y + 7), text, font=f, fill=_alpha((17, 17, 17), a))
        img.alpha_composite(layer)

    def _grid(self, img, d, x0, y0, columns, rows, fsize, max_w, max_h, hl_cols=None, title=None, alpha=1.0):
        """Draw a result-grid style table; returns (width, height)."""
        hl_cols = hl_cols or {}
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        size = fsize
        while True:
            fh, fr = font("Inter", size, True), font("Inter", size)
            pad = size * 0.8
            widths = []
            for ci, c in enumerate(columns):
                cells = [str(r[ci]) if ci < len(r) else "" for r in rows]
                widths.append(max([fh.getlength(str(c))] + [fr.getlength(v) for v in cells]) + pad * 2)
            rh = size * 1.75
            head = size * 1.5 if title else 0
            fits_rows = head + rh * (len(rows) + 1) <= max_h
            if (sum(widths) <= max_w and fits_rows) or size <= 22:
                break
            size -= 2
        rh = size * 1.75
        y = y0
        if title:
            ld.text((x0, y), title, font=font("Inter", int(size * 0.9), True), fill=_alpha(MUTED, alpha))
            y += size * 1.5
        n_fit = max(0, int((y0 + max_h - y - rh) // rh))
        if n_fit < len(rows):  # still too many: say so instead of silently cropping
            n_fit = max(0, n_fit - 1)
        shown = rows[:n_fit]
        tw = sum(widths)
        ld.rectangle([x0, y, x0 + tw, y + rh], fill=_alpha(GRID_HEAD, alpha))
        x = x0
        col_x = []
        for ci, c in enumerate(columns):
            col_x.append((x, x + widths[ci]))
            ld.text((x + pad, y + rh * 0.2), str(c), font=fh, fill=_alpha(TEXT, alpha))
            x += widths[ci]
        for ri, r in enumerate(shown):
            yy = y + rh * (ri + 1)
            if ri % 2:
                ld.rectangle([x0, yy, x0 + tw, yy + rh], fill=_alpha((36, 38, 44), alpha))
            for ci in range(len(columns)):
                v = str(r[ci]) if ci < len(r) else ""
                ld.text((col_x[ci][0] + pad, yy + rh * 0.2), v, font=fr, fill=_alpha((214, 216, 222), alpha))
        hgt = rh * (len(shown) + 1)
        if len(shown) < len(rows):
            ld.text((x0 + pad, y + hgt + rh * 0.2), f"+ {len(rows) - len(shown)} more rows", font=fr, fill=_alpha(MUTED, alpha))
        for xa, xb in col_x[1:]:
            ld.line([xa, y, xa, y + hgt], fill=_alpha(GRID_LINE, alpha), width=1)
        ld.rectangle([x0, y, x0 + tw, y + hgt], outline=_alpha(GRID_LINE, alpha), width=2)
        img.alpha_composite(layer)
        for ci, (a, label) in hl_cols.items():
            if ci >= len(col_x) or a <= 0:
                continue
            xa, xb = col_x[ci]
            ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            od.rounded_rectangle([xa - 4, y - 4, xb + 4, y + hgt + 4], 10, fill=_alpha(AMBER, 0.16 * a),
                                 outline=_alpha(AMBER, a), width=5)
            img.alpha_composite(ov)
            if label:
                self._pill(img, label, xa, y + hgt + 12, a)
        return tw, (y - y0) + hgt

    def _tables(self, img, d, y0, y1, tables_alpha, hls, zoom):
        tabs = self.spec.get("tables") or []
        vis = [(i, a) for i, a in enumerate(tables_alpha) if a > 0 and i < len(tabs)]
        if not vis:
            return
        y = y0 + 20
        avail = y1 - y0 - 30
        per = avail / len(vis)
        for i, a in vis:
            t = tabs[i]
            hl = {}
            for hi, ha in hls:
                h = self.ev["highlights"][hi]
                if h.get("kind") == "column" and h.get("table") == i and h.get("column") in t["columns"]:
                    hl[t["columns"].index(h["column"])] = (ha, h.get("label"))
            dy = (1 - a) * 30
            self._grid(img, d, 32, y + dy, t["columns"], t["rows"], int(33 * zoom), W0 - 64, per - 20,
                       hl, title=t["name"], alpha=a)
            y += per

    def _result(self, img, d, y0, y1, rows, zoom):
        r = self.result
        d.text((32, y0 + 14), "Result Grid", font=font("Inter", 26, True), fill=MUTED)
        if r.get("error"):
            return
        self._grid(img, d, 32, y0 + 56, r["columns"], r["rows"][:rows], int(42 * zoom), W0 - 64, y1 - y0 - 70)

    def _output(self, d, log: bool):
        y = H0 - 150
        d.rectangle([0, y, W0, H0], fill=(24, 25, 29))
        d.rectangle([0, y, W0, y + 40], fill=BAR)
        d.text((24, y + 7), "Action Output", font=font("Inter", 22, True), fill=MUTED)
        if log and self.query:
            r = self.result or {}
            ok = not r.get("error")
            cy = y + 82
            d.ellipse([24, cy - 14, 52, cy + 14], fill=GREEN if ok else RED)
            if ok:
                d.line([(31, cy), (36, cy + 6), (45, cy - 7)], fill=(20, 20, 20), width=4)
            else:
                d.line([(32, cy - 7), (44, cy + 7)], fill=(20, 20, 20), width=4)
                d.line([(32, cy + 7), (44, cy - 7)], fill=(20, 20, 20), width=4)
            q1 = re.sub(r"\s+", " ", self.query).strip()
            msg = f"{len(r.get('rows') or [])} row(s) returned" if ok else (r.get("error") or "Error")[:60]
            fq = font("JetBrains Mono", 24)
            room = W0 - 90 - fq.getlength("   " + msg) - 20
            while q1 and fq.getlength(q1 + "…") > room:
                q1 = q1[:-1]
            d.text((70, cy - 15), f"{q1}…   ", font=fq, fill=(200, 202, 208))
            d.text((70 + fq.getlength(q1 + "…   "), cy - 15), msg, font=fq, fill=GREEN if ok else RED)

    def _card(self, img, area, a: float):
        y0, y1 = area
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rectangle([0, y0, W0, y1 + 200], fill=_alpha((22, 23, 27), a))
        kick = self.spec.get("kicker") or ""
        y = y0 + 64
        hook = self.spec.get("hook") or ""
        if hook:
            hs, hl = fit_text(hook, "Inter Black", W0 - 140, 160, 54, 40)
            y = draw_rich(ld, hl, "Inter Black", hs, 70, y, _alpha((214, 216, 222), a), 1.15) + 28
        if kick:
            ld.text((70, y), kick, font=font("Inter Black", 36), fill=_alpha(AMBER, a))
            y += 76
        q = self.spec.get("question") or ""
        size, lines = fit_text(q, "Inter Black", W0 - 140, y1 + 150 - y, 112, 86)
        draw_rich(ld, lines, "Inter Black", size, 70, y, _alpha((255, 255, 255), a), 1.12)
        img.alpha_composite(layer)

    def _challenge(self, img, area, a: float):
        y0, y1 = area
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rectangle([0, y0, W0, y1 + 200], fill=_alpha((22, 23, 27), a))
        ld.rounded_rectangle([70, y0 + 70, 70 + 300, y0 + 128], 29, fill=_alpha(AMBER, a))
        ld.text((96, y0 + 77), "YOUR TURN", font=font("Inter Black", 36), fill=_alpha((17, 17, 17), a))
        size, lines = fit_text(self.spec.get("challenge") or "", "Inter Black", W0 - 140, y1 - y0 - 120, 84, 56)
        draw_rich(ld, lines, "Inter Black", size, 70, y0 + 170, _alpha((255, 255, 255), a), 1.15)
        img.alpha_composite(layer)

    def _cursor(self, img, top, y_ed, typed, size, k):
        start = self.char_xy[min(typed, len(self.char_xy) - 1)] if self.char_xy else (300, y_ed + 40)
        end = getattr(self, "exec_btn", (W0 - 140, top + 90))
        x = lerp(start[0] + 30, end[0], k)
        y = lerp(start[1] + size, end[1], k) - 40 * math.sin(math.pi * k)
        s = 1.4
        pts = [(0, 0), (0, 34), (9, 26), (16, 41), (22, 38), (15, 24), (27, 24)]
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        if k >= 0.99:
            ld.ellipse([x - 34, y - 34, x + 34, y + 34], outline=_alpha(AMBER, 0.9), width=5)
        ld.polygon([(x + px * s, y + py * s) for px, py in pts], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
        img.alpha_composite(layer)

    def _follow(self, img, a: float):
        text = self.spec.get("follow") or ""
        handle = self.spec.get("handle") or ""
        if not text and not handle:
            return
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        size, lines = fit_text(text, "Inter Black", 860, 170, 60, 40)
        h = len(lines) * size * 1.12 + (70 if handle else 0) + 70
        y0 = H0 * 0.70 - h / 2 + (1 - a) * 60
        ld.rounded_rectangle([60, y0, W0 - 60, y0 + h], 36, fill=(17, 19, 24, int(235 * a)))
        ld.rounded_rectangle([60, y0, 76, y0 + h], 8, fill=_alpha(AMBER, a))
        y = draw_rich(ld, lines, "Inter Black", size, 110, y0 + 34, _alpha((255, 255, 255), a), 1.12)
        if handle:
            ld.text((110, y + 8), handle, font=font("Inter", 44, True), fill=_alpha(AMBER, a))
        img.alpha_composite(layer)


def make(project: dict, events: dict | None = None) -> "Workbench":
    """The renderer for the project's explainer screen (SQL Workbench, AI chat, dashboard)."""
    kind = (project.get("workbench") or {}).get("screen") or "sql"
    if kind != "sql":
        from .screens import SCREENS
        if kind in SCREENS:
            return SCREENS[kind](project, events)
    return Workbench(project, events)


# ---------------------------------------------------------------------- timing

def source_to_timeline(project: dict):
    """Map (asset, source seconds) → timeline seconds; times inside cut-out parts move to the
    next kept moment, so events survive later trims."""
    placed = layout(project)

    def f(aid: str | None, s: float | None) -> float | None:
        if s is None:
            return None
        best = None
        for pl in placed:
            c = pl.clip
            if aid and c["assetId"] != aid:
                continue
            if c["in"] - 1e-3 <= s < c["out"] + 1e-3:
                return pl.to_timeline(min(max(s, c["in"]), c["out"]))
            if c["in"] > s and (best is None or pl.start < best):
                best = pl.start
        return best
    return f


def resolve_events(project: dict) -> dict:
    """Workbench events (stored in source time) → timeline time."""
    wb = project.get("workbench") or {}
    ev = wb.get("events") or {}
    aid = ev.get("asset")
    m = source_to_timeline(project)
    tl = lambda s: m(aid, s)  # noqa: E731
    out = {k: tl(ev.get(k)) for k in ("card_end", "type_start", "type_end", "execute", "challenge", "outro",
                                      "answer_end", "insight")}
    out["elements"] = {k: tl(v) for k, v in (ev.get("elements") or {}).items()}
    out["tables"] = [tl(x) for x in ev.get("tables", [])]
    out["keys"] = [[c, tl(s)] for c, s in ev.get("keys", []) if tl(s) is not None]
    out["grow"] = [[tl(a), tl(b)] for a, b in ev.get("grow", []) if tl(a) is not None and tl(b) is not None]
    out["highlights"] = [{**h, "start": tl(h["start"]), "end": tl(h["end"])} for h in ev.get("highlights", [])
                         if tl(h["start"]) is not None and tl(h["end"]) is not None]
    return out


# ---------------------------------------------------------------------- output

# Cached renders are keyed by this file's code too, so an app update never reuses stale frames.
RENDERER_VERSION = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:10]


def spec_key(project: dict, W: int, H: int, fps: int, t0: float, t1: float) -> str:
    ev = resolve_events(project)
    payload = json.dumps([project.get("workbench"), ev, W, H, fps, round(t0, 3), round(t1, 3), RENDERER_VERSION],
                         sort_keys=True, default=str)
    return hashlib.sha1(payload.encode()).hexdigest()[:14]


def still(project: dict, t: float, W: int, H: int, cache: Path) -> Path:
    wb = make(project)
    img = wb.frame(t, W, H)
    key = hashlib.sha1(img.tobytes()).hexdigest()[:14]
    out = cache / "workbench" / f"still_{key}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.is_file():
        img.save(out)
    return out


def bake(project: dict, W: int, H: int, fps: int, cache: Path, t0: float = 0.0, t1: float | None = None,
         job=None, p0: float = 0.0, p1: float = 1.0) -> Path:
    """Render [t0, t1) of the Workbench to an alpha video (QuickTime Animation, lossless)."""
    t1 = total_duration(project) if t1 is None else t1
    key = spec_key(project, W, H, fps, t0, t1)
    out = cache / "workbench" / f"wb_{key}.mov"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mov")
    wb = make(project)
    n = max(1, int(round((t1 - t0) * fps)))
    proc = subprocess.Popen([FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                             "-r", str(fps), "-i", "-", "-c:v", "qtrle", "-pix_fmt", "argb", str(tmp)],
                            stdin=subprocess.PIPE)
    last_state, last_bytes = None, b""
    try:
        for i in range(n):
            st = wb.state(t0 + i / fps)
            if st != last_state:
                img = wb.draw(st)
                if (W, H) != (W0, H0):
                    img = img.resize((W, H), Image.LANCZOS)
                last_bytes, last_state = img.tobytes(), st
            proc.stdin.write(last_bytes)  # type: ignore[union-attr]
            if job is not None and i % 30 == 0:
                job.update(p0 + (p1 - p0) * i / n, "Drawing the Workbench screen")
    finally:
        proc.stdin.close()  # type: ignore[union-attr]
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("Workbench render failed")
    tmp.rename(out)
    return out


# ---------------------------------------------------------------------- sound effects

def _click(sr: int, rng, dur: float = 0.012, amp: float = 0.3, tone: float = 0.0):
    import numpy as np
    n = int(sr * dur)
    t = np.arange(n) / sr
    env = np.exp(-t / (dur / 4))
    noise = rng.standard_normal(n)
    noise = np.convolve(noise, [0.5, 0.3, 0.2], mode="same")  # soften the top end
    sig = noise * env
    if tone:
        sig = 0.6 * sig + 0.8 * np.sin(2 * np.pi * tone * t) * env
    return (amp * sig).astype(np.float32)


def sfx_events(wb: "Workbench", t0: float, t1: float) -> list[tuple[float, str]]:
    """(time, kind) of the Workbench sounds: a key click per typed character, the Execute
    click, a soft tick for each result row."""
    out: list[tuple[float, str]] = []
    e = wb.ev
    ts, te = e.get("type_start"), e.get("type_end")
    if ts is not None and te is not None and wb.query:
        last, t = 0, ts
        while t <= te + 0.05:
            n = wb.typed(t)
            if n > last:
                if not wb.query[last:n].isspace():
                    out.append((t, "key"))
                last = n
            t += 1 / 90
    for k, at in (e.get("elements") or {}).items():  # dashboard tiles and charts popping in
        if at is not None:
            out.append((at, "row"))
    ex = e.get("execute")
    if ex is not None and wb.result:
        out.append((ex, "click"))
        for i in range(len(wb.result["rows"])):
            out.append((ex + 0.15 + i * 0.22, "row"))
    return [(t - t0, k) for t, k in out if t0 <= t < t1]


def sfx(project: dict, cache: Path, t0: float, t1: float, sr: int = 48000) -> Path | None:
    """Render the Workbench sound effects for [t0, t1) to a WAV (cached)."""
    import wave

    import numpy as np
    wb = make(project)
    evs = sfx_events(wb, t0, t1)
    if not evs:
        return None
    key = hashlib.sha1(json.dumps([evs, sr, RENDERER_VERSION]).encode()).hexdigest()[:14]
    out = cache / "workbench" / f"sfx_{key}.wav"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    buf = np.zeros(int((t1 - t0) * sr) + sr, np.float32)
    for t, kind in evs:
        if kind == "key":
            s = _click(sr, rng, 0.010 + rng.random() * 0.006, 0.16 + rng.random() * 0.08)
        elif kind == "click":
            s = np.concatenate([_click(sr, rng, 0.008, 0.45), np.zeros(int(sr * 0.05), np.float32),
                                _click(sr, rng, 0.008, 0.3)])
        else:
            s = _click(sr, rng, 0.03, 0.12, tone=1400.0)
        i = int(t * sr)
        j = min(len(buf), i + len(s))
        if i < len(buf):
            buf[i:j] += s[: j - i]
    pcm = (np.clip(buf, -1, 1) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return out
