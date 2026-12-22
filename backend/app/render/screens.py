"""More explainer screens for split-screen Reels, sharing the Workbench machinery (question
card from frame 0, 40/60 split, grow while explaining, challenge card, outro slide, follow
card, sound effects). All have a generic look on purpose: no product names, logos or
branding, so they can't be mistaken for a real app.

  chat       an AI chat: your prompt types into the input box in sync with your speech, is
             sent, "thinking" dots, then the answer streams in; phrases light up when you
             talk about them.
  dashboard  a marketing dashboard: KPI tiles count up, a line chart draws and channel bars
             grow as you name them; tiles/charts are boxed when you come back to them.
"""
from __future__ import annotations

import math
import re

from PIL import Image, ImageDraw

from .workbench import (AMBER, BAR, BG, H0, MUTED, TEXT, TOOL, W0, Workbench, _alpha, _family_for, ease, font, lerp,
                        ramp)

ACCENT = (124, 92, 255)
GREEN = (52, 199, 89)
RED = (255, 95, 87)


def wrap_chars(text: str, family: str, size: int, width: float) -> list[list[tuple[str, int, str]]]:
    """Wrap text into lines of (word, start char index, font family); "\\n" starts a new line."""
    lines: list[list[tuple[str, int, str]]] = [[]]
    widths = [0.0]
    sp = font(family, size).getlength(" ")
    for m in re.finditer(r"\n|[^\s]+", text):
        w = m.group(0)
        if w == "\n":
            lines.append([])
            widths.append(0.0)
            continue
        fam = _family_for(w, family)
        ww = font(fam, size).getlength(w)
        if lines[-1] and widths[-1] + sp + ww > width:
            lines.append([])
            widths.append(0.0)
        widths[-1] += (sp if lines[-1] else 0) + ww
        lines[-1].append((w, m.start(), fam))
    return lines


def split_value(v) -> tuple[str, float, int, str]:
    """'$12.4K' → ('$', 12.4, 1, 'K'); counts up the number, keeps the rest."""
    s = str(v)
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", s)
    if not m:
        return s, 0.0, 0, ""
    num = m.group(0).replace(",", "")
    dec = len(num.split(".")[1]) if "." in num else 0
    return s[:m.start()], float(num), dec, s[m.end():]


def fmt_value(prefix: str, x: float, dec: int, suffix: str, commas: bool) -> str:
    body = f"{x:,.{dec}f}" if commas else f"{x:.{dec}f}"
    return f"{prefix}{body}{suffix}"


class _Screen(Workbench):
    """Common frame: window chrome, body area, card/challenge/follow/outro from Workbench."""
    default_title = "Screen"
    default_kicker = ""
    default_follow = "Follow for more tips"

    def __init__(self, project: dict, events: dict | None = None):
        super().__init__(project, events)
        if self.spec.get("kicker") in (None, "", "SQL INTERVIEW QUESTION"):
            self.spec = {**self.spec, "kicker": self.default_kicker}
        if self.spec.get("follow") == "Follow for more SQL interview questions":
            self.spec = {**self.spec, "follow": self.default_follow}

    def _chrome(self, d, top: float):
        d.rectangle([0, top, W0, H0], fill=BG)
        d.rectangle([0, top, W0, top + 64], fill=BAR)
        for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
            cx = 36 + i * 32
            d.ellipse([cx - 10, top + 22, cx + 10, top + 42], fill=c)
        title = self.spec.get("title")
        if not title or title == "MySQL Workbench":
            title = self.default_title
        d.text((140, top + 18), title, font=font("Inter", 28, True), fill=(201, 204, 211))
        d.rectangle([0, top + 64, W0, top + 122], fill=TOOL)

    def draw(self, st: tuple) -> Image.Image:
        card, grow, chal, outro, follow = st[0], st[1], st[2], st[3], st[4]
        sp = self.spec
        img = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
        top = lerp(H0 * float(sp["split"]), H0 * (1 - float(sp["grow"])), grow)
        slide = int((H0 - top + 40) * outro)
        if slide < H0 - top:
            d = ImageDraw.Draw(img)
            self._chrome(d, top)
            body = (top + 122, H0 - 150 - 200)  # caption band (200 px) above the bottom strip (150 px)
            self.body(img, d, top, body, st)
            if card > 0:
                self._card(img, (top + 122, body[1]), card)
            if chal > 0:
                self._challenge(img, (top + 122, body[1]), chal)
            if slide:
                moved = Image.new("RGBA", (W0, H0), (0, 0, 0, 0))
                moved.alpha_composite(img.crop((0, 0, W0, H0 - slide)), (0, slide))
                img = moved
        if follow > 0:
            self._follow(img, follow)
        return img

    def common(self, t: float) -> tuple:
        e = self.ev
        q = lambda v: round(v * 24) / 24  # noqa: E731
        grow = 0.0
        for s, en in e.get("grow", []):
            grow = max(grow, min(ramp(t, s, 0.4), 1.0 - ramp(t, en, 0.4)))
        card = 1.0 - ramp(t, e.get("card_end"), 0.35)
        chal = q(ramp(t, e.get("challenge"), 0.35)) if self.spec.get("challenge") else 0.0
        return (q(card), q(grow), chal, q(ramp(t, e.get("outro"), 0.5)), q(ramp(t, (e.get("outro") or 1e9) + 0.35, 0.4)))

    def highlights(self, t: float) -> tuple:
        q = lambda v: round(v * 24) / 24  # noqa: E731
        return tuple((i, q(min(ramp(t, h["start"], 0.2), 1.0 - ramp(t, h["end"], 0.2))))
                     for i, h in enumerate(self.ev.get("highlights", [])) if h["start"] - 0.01 <= t < h["end"] + 0.21)


# ---------------------------------------------------------------------------- AI chat

class ChatScreen(_Screen):
    default_title = "AI Assistant"
    default_kicker = "AI PROMPT OF THE DAY"
    default_follow = "Follow for more AI prompts"

    def __init__(self, project: dict, events: dict | None = None):
        super().__init__(project, events)
        self.query = self.spec.get("prompt") or ""   # typed like the SQL query (typing sound too)
        self.answer = self.spec.get("answer") or ""
        self.result = {"rows": []}

    def answer_chars(self, t: float) -> int:
        e = self.ev
        if e.get("execute") is None:
            return 0
        a0 = e["execute"] + 0.9
        a1 = e.get("answer_end") or (a0 + len(self.answer) / 40)
        if t <= a0:
            return 0
        return min(len(self.answer), int(len(self.answer) * (t - a0) / max(0.2, a1 - a0)) + 1)

    def state(self, t: float) -> tuple:
        e = self.ev
        typed = self.typed(t)
        send = e.get("execute")
        sent = send is not None and t >= send
        typing = e.get("type_start") is not None and e["type_start"] <= t < (send if send is not None else 1e9)
        caret = typing and int(t * 2.4) % 2 == 0
        pressed = send is not None and send <= t < send + 0.2
        thinking = sent and t < send + 0.9 and int((t - send) * 6) % 3 if sent else -1
        n = self.answer_chars(t) if sent else 0
        return self.common(t) + (typed, caret, sent, pressed, thinking, n, self.highlights(t))

    def body(self, img, d, top, area, st):
        typed, caret, sent, pressed, thinking, n, hls = st[5:]
        y0, y1 = area
        size = 34
        # conversation
        y = y0 + 28
        lines_h = 0
        if sent:
            pl = wrap_chars(self.query, "Inter", size, 700)
            bw = max(sum(font(f, size).getlength(w) for w, _, f in ln) + font("Inter", size).getlength(" ") * (len(ln) - 1)
                     for ln in pl) + 56
            bh = len(pl) * size * 1.35 + 36
            x0 = W0 - 40 - bw
            d.rounded_rectangle([x0, y, W0 - 40, y + bh], 26, fill=ACCENT)
            yy = y + 18
            for ln in pl:
                xx = x0 + 28
                for w, _, f in ln:
                    d.text((xx, yy), w, font=font(f, size), fill=(255, 255, 255))
                    xx += font(f, size).getlength(w + " ")
                yy += size * 1.35
            y += bh + 30
            # assistant
            d.ellipse([40, y, 96, y + 56], fill=(46, 48, 56))
            self._spark(d, 68, y + 28, 15)
            if thinking is not False and thinking >= 0 and n == 0:
                for k in range(3):
                    c = 200 if k == thinking else 110
                    d.ellipse([124 + k * 30, y + 20, 140 + k * 30, y + 36], fill=(c, c, c + 8))
            else:
                al = wrap_chars(self.answer[:n], "Inter", 36, W0 - 190)
                lh = 36 * 1.42
                avail = y1 - y - 10
                total = len(al) * lh
                shift = max(0.0, total - avail)  # scroll: keep the newest line in view
                layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
                ld = ImageDraw.Draw(layer)
                ax0 = 124
                sp36 = font("Inter", 36).getlength(" ")
                placed = []  # (x, y, width, word, family, char index)
                yy = y + 8 - shift
                for ln in al:
                    xx = ax0
                    for w, i, f in ln:
                        ww = font(f, 36).getlength(w)
                        placed.append((xx, yy, ww, w, f, i))
                        xx += ww + sp36
                    yy += lh
                for i, a in hls:  # boxes first, so the words stay readable on top
                    h = self.ev["highlights"][i]
                    s0, s1 = h.get("chars", [0, 0])
                    if a <= 0 or s1 > n:
                        continue
                    for xx, yy, ww, w, f, wi in placed:
                        if s0 <= wi < s1 and yy > y - 4:
                            ld.rounded_rectangle([xx - 6, yy - 4, xx + ww + 6, yy + 46], 8,
                                                 fill=_alpha(AMBER, 0.22 * a), outline=_alpha(AMBER, a), width=3)
                for xx, yy, ww, w, f, wi in placed:
                    if yy > y - 4:
                        ld.text((xx, yy), w, font=font(f, 36), fill=(226, 228, 234, 255))
                img.alpha_composite(layer.crop((0, int(y), W0, int(y1))), (0, int(y)))
        self._input(img, typed, caret, sent, pressed)

    def _input(self, img, typed, caret, sent, pressed):
        # input box (bottom strip)
        d = ImageDraw.Draw(img)
        by0 = H0 - 132
        d.rectangle([0, H0 - 150, W0, H0], fill=(24, 25, 29))
        d.rounded_rectangle([28, by0, W0 - 28, by0 + 96], 48, fill=(43, 45, 51), outline=(70, 73, 82), width=2)
        txt = "" if sent else self.query[:typed]
        f = font("Inter", 32)
        if txt:
            shown = txt.replace("\n", " ")
            while f.getlength(shown) > W0 - 230:
                shown = shown[1:]
            d.text((64, by0 + 30), shown, font=f, fill=TEXT)
            cx = 64 + f.getlength(shown)
        else:
            d.text((64, by0 + 30), "Message the assistant…", font=f, fill=(120, 124, 135))
            cx = 64
        if caret:
            d.rectangle([cx + 3, by0 + 28, cx + 6, by0 + 70], fill=TEXT)
        sx = W0 - 96
        d.ellipse([sx - 34, by0 + 14, sx + 34, by0 + 82], fill=AMBER if pressed or (txt and not sent) else (70, 73, 82))
        d.polygon([(sx - 12, by0 + 34), (sx + 16, by0 + 48), (sx - 12, by0 + 62), (sx - 6, by0 + 48)], fill=(20, 20, 20))
        if pressed:
            d.ellipse([sx - 52, by0 - 4, sx + 52, by0 + 100], outline=AMBER, width=4)

    @staticmethod
    def _spark(d, cx, cy, r):
        pts = []
        for k in range(8):
            a = k * math.pi / 4
            rr = r if k % 2 == 0 else r * 0.35
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=(255, 255, 255))


# ---------------------------------------------------------------------------- marketing dashboard

class DashboardScreen(_Screen):
    default_title = "Campaign Dashboard"
    default_kicker = "DIGITAL MARKETING"
    default_follow = "Follow for more marketing tips"

    def __init__(self, project: dict, events: dict | None = None):
        super().__init__(project, events)
        self.kpis = list(self.spec.get("kpis") or [])[:4]
        self.chart = self.spec.get("chart") or {}
        self.bars = self.spec.get("bars") or {}
        self.query = ""
        self.result = None

    def element_ids(self) -> list[str]:
        ids = [f"kpi{i}" for i in range(len(self.kpis))]
        if self.chart.get("values"):
            ids.append("chart")
        if self.bars.get("items"):
            ids.append("bars")
        return ids

    def state(self, t: float) -> tuple:
        e = self.ev
        q = lambda v: round(v * 30) / 30  # noqa: E731
        at = e.get("elements") or {}
        prog = tuple(q(min(1.0, max(0.0, (t - at[k]) / (1.4 if k in ("chart", "bars") else 0.9))))
                     if at.get(k) is not None else 0.0 for k in self.element_ids())
        insight = q(ramp(t, e.get("insight"), 0.4)) if self.spec.get("insight") else 0.0
        return self.common(t) + (prog, self.highlights(t), insight)

    def body(self, img, d, top, area, st):
        prog, hls, insight = st[5:]
        y0, y1 = area
        ids = self.element_ids()
        P = dict(zip(ids, prog))
        hl = {}
        for i, a in hls:
            h = self.ev["highlights"][i]
            hl[h.get("target")] = (a, h.get("label"))
        d.text((32, top + 78), "Last 30 days", font=font("Inter", 26, True), fill=MUTED)
        d.rounded_rectangle([W0 - 230, top + 74, W0 - 28, top + 112], 19, fill=(58, 61, 69))
        d.text((W0 - 210, top + 80), "All channels", font=font("Inter", 24, True), fill=TEXT)
        gap = 18
        n = len(self.kpis)
        cols = 2 if n == 4 else max(1, n)
        rows = 2 if n == 4 else 1
        th = 132
        tw = (W0 - 64 - gap * (cols - 1)) / cols
        y = y0 + 20
        boxes = {}
        for i, k in enumerate(self.kpis):
            p = P.get(f"kpi{i}", 0.0)
            r, c = divmod(i, cols)
            x = 32 + c * (tw + gap)
            yy = y + r * (th + gap)
            boxes[f"kpi{i}"] = (x, yy, x + tw, yy + th)
            if p <= 0:
                d.rounded_rectangle([x, yy, x + tw, yy + th], 22, outline=(52, 55, 63), width=2)
                continue
            a = ease(min(1.0, p * 3))
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            dy = (1 - a) * 24
            ld.rounded_rectangle([x, yy + dy, x + tw, yy + th + dy], 22, fill=(39, 41, 48, int(255 * a)))
            ld.text((x + 26, yy + 18 + dy), str(k.get("label", "")), font=font("Inter", 26, True), fill=_alpha(MUTED, a))
            pre, num, dec, suf = split_value(k.get("value", ""))
            val = fmt_value(pre, num * ease(p), dec, suf, commas=num >= 1000) if num else str(k.get("value", ""))
            ld.text((x + 26, yy + 56 + dy), val, font=font("Inter Black", 54), fill=_alpha((255, 255, 255), a))
            delta = str(k.get("delta") or "")
            if delta:
                up = not delta.strip().startswith("-")
                col = GREEN if up else RED
                f = font("Inter", 24, True)
                dw = f.getlength(delta) + 28
                ld.rounded_rectangle([x + tw - dw - 22, yy + 20 + dy, x + tw - 22, yy + 56 + dy], 18, fill=_alpha(col, 0.22 * a))
                ld.text((x + tw - dw - 8, yy + 24 + dy), delta, font=f, fill=_alpha(col, a))
            img.alpha_composite(layer)
        y = y + rows * (th + gap) + 4
        ch = y1 - y - 10
        half = (W0 - 64 - gap) / 2 if (self.chart.get("values") and self.bars.get("items")) else W0 - 64
        x = 32
        if self.chart.get("values"):
            boxes["chart"] = (x, y, x + half, y + ch)
            self._line_chart(img, (x, y, x + half, y + ch), P.get("chart", 0.0))
            x += half + gap
        if self.bars.get("items"):
            boxes["bars"] = (x, y, x + half, y + ch)
            self._bar_chart(img, (x, y, x + half, y + ch), P.get("bars", 0.0))
        for key, (a, label) in hl.items():
            if key not in boxes or a <= 0:
                continue
            bx = boxes[key]
            ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            od.rounded_rectangle([bx[0] - 6, bx[1] - 6, bx[2] + 6, bx[3] + 6], 26, fill=_alpha(AMBER, 0.08 * a),
                                 outline=_alpha(AMBER, a), width=5)
            img.alpha_composite(ov)
            if label:
                self._pill(img, label, bx[0], min(bx[3] + 12, y1 - 54), a)
        # bottom strip: the takeaway
        d = ImageDraw.Draw(img)
        d.rectangle([0, H0 - 150, W0, H0], fill=(24, 25, 29))
        d.rectangle([0, H0 - 150, W0, H0 - 110], fill=BAR)
        d.text((24, H0 - 143), "Insights", font=font("Inter", 22, True), fill=MUTED)
        if insight > 0:
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            cy = H0 - 68
            ld.ellipse([24, cy - 14, 52, cy + 14], fill=_alpha(GREEN, insight))
            ld.line([(31, cy), (36, cy + 6), (45, cy - 7)], fill=(20, 20, 20, int(255 * insight)), width=4)
            ld.text((70, cy - 18), str(self.spec.get("insight"))[:60], font=font("Inter", 30, True), fill=_alpha(TEXT, insight))
            img.alpha_composite(layer)

    def _card_bg(self, img, box, a):
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(box, 22, fill=(39, 41, 48, int(255 * a)))
        img.alpha_composite(layer)

    def _line_chart(self, img, box, p):
        x0, y0, x1, y1 = box
        if p <= 0:
            ImageDraw.Draw(img).rounded_rectangle(box, 22, outline=(52, 55, 63), width=2)
            return
        a = ease(min(1.0, p * 4))
        self._card_bg(img, box, a)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.text((x0 + 24, y0 + 18), str(self.chart.get("label", "")), font=font("Inter", 26, True), fill=_alpha(MUTED, a))
        vals = [float(v) for v in self.chart["values"]]
        lo, hi = min(0.0, min(vals)), max(vals) or 1.0
        px0, px1, py0, py1 = x0 + 30, x1 - 30, y0 + 80, y1 - 56
        for g in range(4):
            gy = py0 + (py1 - py0) * g / 3
            ld.line([(px0, gy), (px1, gy)], fill=(58, 61, 69, int(160 * a)), width=1)
        pts = [(px0 + (px1 - px0) * i / max(1, len(vals) - 1), py1 - (py1 - py0) * (v - lo) / (hi - lo)) for i, v in enumerate(vals)]
        k = ease(p)
        n = k * (len(pts) - 1)
        shown = pts[: int(n) + 1]
        if int(n) < len(pts) - 1:
            f = n - int(n)
            (ax, ay), (bx, by) = pts[int(n)], pts[int(n) + 1]
            shown.append((ax + (bx - ax) * f, ay + (by - ay) * f))
        if len(shown) >= 2:
            area = shown + [(shown[-1][0], py1), (shown[0][0], py1)]
            ld.polygon(area, fill=_alpha(ACCENT, 0.18 * a))
            ld.line(shown, fill=_alpha((160, 140, 255), a), width=6, joint="curve")
        tx, ty = shown[-1]
        ld.ellipse([tx - 10, ty - 10, tx + 10, ty + 10], fill=(255, 255, 255, int(255 * a)))
        labels = self.chart.get("labels") or []
        if labels:
            step = max(1, len(labels) // 6)
            for i in range(0, len(labels), step):
                if i < len(pts):
                    ld.text((pts[i][0] - 14, py1 + 14), str(labels[i])[:4], font=font("Inter", 20, True), fill=_alpha(MUTED, a))
        img.alpha_composite(layer)

    def _bar_chart(self, img, box, p):
        x0, y0, x1, y1 = box
        if p <= 0:
            ImageDraw.Draw(img).rounded_rectangle(box, 22, outline=(52, 55, 63), width=2)
            return
        a = ease(min(1.0, p * 4))
        self._card_bg(img, box, a)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.text((x0 + 24, y0 + 18), str(self.bars.get("label", "")), font=font("Inter", 26, True), fill=_alpha(MUTED, a))
        items = [(str(nm), float(v)) for nm, v in self.bars["items"]][:6]
        top_v = max((v for _, v in items), default=1.0) or 1.0
        rh = (y1 - y0 - 80) / max(1, len(items))
        f = font("Inter", 24, True)
        lw = max((f.getlength(nm) for nm, _ in items), default=0) + 20
        for i, (nm, v) in enumerate(items):
            k = ease(min(1.0, max(0.0, p * 1.6 - i * 0.12)))
            yy = y0 + 70 + i * rh
            ld.text((x0 + 24, yy + rh / 2 - 14), nm[:14], font=f, fill=_alpha(TEXT, a))
            bw = (x1 - x0 - lw - 130) * v / top_v * k
            ld.rounded_rectangle([x0 + 24 + lw, yy + rh * 0.2, x0 + 24 + lw + max(8, bw), yy + rh * 0.8], 8,
                                 fill=_alpha(AMBER if i == 0 else (110, 120, 255), a))
            ld.text((x0 + 34 + lw + bw, yy + rh / 2 - 14), f"{v * k:,.0f}" if v >= 100 else f"{v * k:.1f}", font=f,
                    fill=_alpha(MUTED, a))
        img.alpha_composite(layer)


SCREENS = {"chat": ChatScreen, "dashboard": DashboardScreen}


# ---------------------------------------------------------------------------- AI chat, phone app look (generic)

THEMES = {
    # background, bubble, input fill, input outline, send button, send icon, muted text
    "charcoal": ((27, 27, 27), (48, 48, 46), (33, 33, 33), (58, 58, 58), (245, 245, 245), (20, 20, 20), (140, 140, 140)),
    "black": ((0, 0, 0), (38, 38, 40), (30, 30, 32), (62, 62, 66), (52, 120, 246), (255, 255, 255), (150, 150, 155)),
}


class MobileChatScreen(ChatScreen):
    """The same prompt → answer timing as the AI chat, drawn like a phone chat app: round menu buttons, a
    greeting with suggestion rows before you send, a rounded input bar with ＋, microphone and voice buttons.
    Generic on purpose: no product logo or name unless you type one as the greeting or placeholder."""
    default_title = ""

    def __init__(self, project: dict, events: dict | None = None):
        super().__init__(project, events)
        th = THEMES.get(self.spec.get("theme") or "charcoal", THEMES["charcoal"])
        self.bg, self.bubble, self.fill, self.outline, self.sendc, self.sendi, self.muted = th
        self.light = False
        self.fg = (238, 238, 238)

    def _chrome(self, d, top: float):
        d.rectangle([0, top, W0, H0], fill=self.bg)
        btn = tuple(min(255, c + (-14 if self.light else 26)) for c in self.bg)
        d.ellipse([28, top + 22, 112, top + 106], fill=btn)
        for k, w in enumerate((36, 24)):
            d.rounded_rectangle([50, top + 52 + k * 20, 50 + w, top + 57 + k * 20], 3, fill=self.fg)
        d.ellipse([W0 - 112, top + 22, W0 - 28, top + 106], fill=btn)
        d.arc([W0 - 92, top + 42, W0 - 48, top + 86], 30, 330, fill=self.fg, width=5)   # a "new chat" circle
        title = self.spec.get("title")
        if title and title not in ("MySQL Workbench", "Screen"):
            d.text((W0 / 2, top + 64), title, font=font("Inter", 30, True), fill=self.fg, anchor="mm")

    def body(self, img, d, top, area, st):
        typed, caret, sent, pressed, thinking, n, hls = st[5:]
        if not sent:
            y0, y1 = area
            cy = (y0 + y1) / 2 - 40
            self._sparkle(d, W0 / 2, cy - 70, 34)
            greet = self.spec.get("greeting") or "What can I help with?"
            f = font("Playfair Display", 56, True)
            while f.getlength(greet) > W0 - 120 and f.size > 30:
                f = font("Playfair Display", f.size - 2, True)
            d.text((W0 / 2, cy + 20), greet, font=f, fill=self.fg, anchor="mm")
            sugg = self.spec.get("suggestions") or []
            for k, sgt in enumerate(sugg[:3]):
                yy = y1 - 40 - (len(sugg[:3]) - k) * 78
                d.rounded_rectangle([60, yy + 18, 96, yy + 54], 8, outline=self.muted, width=3)
                d.text((122, yy + 36), str(sgt)[:34], font=font("Inter", 32), fill=self.fg, anchor="lm")
            self._input(img, typed, caret, sent, pressed)
            return
        # conversation: reuse the chat layout with this theme's colours
        global ACCENT
        keep = ACCENT
        ACCENT = self.bubble
        try:
            super().body(img, d, top, area, st)
        finally:
            ACCENT = keep

    def _sparkle(self, d, cx, cy, r):
        pts = []
        for k in range(8):   # a plain four-point sparkle (generic "AI" mark)
            a = k * math.pi / 4 - math.pi / 2
            rr = r if k % 2 == 0 else r * 0.28
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=self.fg)

    def _input(self, img, typed, caret, sent, pressed):
        d = ImageDraw.Draw(img)
        by0 = H0 - 140
        d.rectangle([0, H0 - 160, W0, H0], fill=self.bg)
        d.rounded_rectangle([24, by0, W0 - 24, by0 + 108], 54, fill=self.fill, outline=self.outline, width=2)
        # ＋ button
        pc = tuple(min(255, c + (-10 if self.light else 18)) for c in self.fill)
        d.ellipse([40, by0 + 14, 120, by0 + 94], fill=pc)
        d.rectangle([77, by0 + 34, 83, by0 + 74], fill=self.fg)
        d.rectangle([60, by0 + 51, 100, by0 + 57], fill=self.fg)
        txt = "" if sent else self.query[:typed]
        f = font("Inter", 34)
        x0 = 144
        if txt:
            shown = txt.replace("\n", " ")
            while f.getlength(shown) > W0 - 400:
                shown = shown[1:]
            d.text((x0, by0 + 54), shown, font=f, fill=self.fg, anchor="lm")
            cx = x0 + f.getlength(shown)
        else:
            d.text((x0, by0 + 54), self.spec.get("placeholder") or "Ask anything", font=f, fill=self.muted, anchor="lm")
            cx = x0
        if caret:
            d.rectangle([cx + 3, by0 + 32, cx + 6, by0 + 76], fill=self.fg)
        # microphone
        mx = W0 - 196
        d.ellipse([mx - 38, by0 + 16, mx + 38, by0 + 92], fill=pc)
        d.rounded_rectangle([mx - 9, by0 + 30, mx + 9, by0 + 62], 9, outline=self.fg, width=4)
        d.arc([mx - 17, by0 + 40, mx + 17, by0 + 72], 0, 180, fill=self.fg, width=4)
        d.line([(mx, by0 + 72), (mx, by0 + 80)], fill=self.fg, width=4)
        # send / voice button: waveform while empty, an arrow when there is text
        sx = W0 - 92
        on = pressed or (txt and not sent)
        d.ellipse([sx - 42, by0 + 12, sx + 42, by0 + 96], fill=self.sendc)
        if txt or pressed:
            d.polygon([(sx, by0 + 30), (sx + 18, by0 + 52), (sx + 6, by0 + 52), (sx + 6, by0 + 78), (sx - 6, by0 + 78),
                       (sx - 6, by0 + 52), (sx - 18, by0 + 52)], fill=self.sendi)
        else:
            for k, h in enumerate((10, 22, 32, 22, 10)):
                x = sx - 24 + k * 12
                d.rounded_rectangle([x - 2, by0 + 54 - h / 2, x + 2, by0 + 54 + h / 2], 2, fill=self.sendi)
        if pressed and on:
            d.ellipse([sx - 58, by0 - 4, sx + 58, by0 + 112], outline=self.sendc, width=4)


SCREENS["chat-mobile"] = MobileChatScreen


# ---------------------------------------------------------------------------- ads manager (generic)

class AdsScreen(_Screen):
    """A generic ads-manager style screen: campaign rows with on/off toggles, budget,
    results and cost per result, an ad preview, and a Publish click."""
    default_title = "Ad Campaigns"
    default_kicker = "ADS, STEP BY STEP"
    default_follow = "Follow for more ads tips"
    COLS = [("budget", "Budget"), ("results", "Results"), ("cpr", "Cost / result")]

    def __init__(self, project: dict, events: dict | None = None):
        super().__init__(project, events)
        self.rows = list(self.spec.get("campaigns") or [])[:4]
        self.ad = self.spec.get("ad") or {}
        self.query = ""
        self.result = {"rows": []}

    def element_ids(self) -> list[str]:
        return [f"row{i}" for i in range(len(self.rows))] + (["ad"] if self.ad.get("headline") else [])

    def state(self, t: float) -> tuple:
        e = self.ev
        q = lambda v: round(v * 30) / 30  # noqa: E731
        at = e.get("elements") or {}
        prog = tuple(q(min(1.0, max(0.0, (t - at[k]) / 0.8))) if at.get(k) is not None else 0.0 for k in self.element_ids())
        pub = e.get("execute")
        pressed = pub is not None and pub <= t < pub + 0.2
        published = q(ramp(t, (pub + 0.15) if pub is not None else None, 0.4))
        return self.common(t) + (prog, self.highlights(t), pressed, published)

    def body(self, img, d, top, area, st):
        prog, hls, pressed, published = st[5:]
        y0, y1 = area
        P = dict(zip(self.element_ids(), prog))
        hl = {}
        for i, a in hls:
            h = self.ev["highlights"][i]
            hl[h.get("target")] = (a, h.get("label"))
        # toolbar: tabs + objective + Publish
        tabs = ["Campaigns", "Ad sets", "Ads"]
        x = 28
        for i, tb in enumerate(tabs):
            f = font("Inter", 26, True)
            if i == 0:
                d.rounded_rectangle([x - 10, top + 72, x + f.getlength(tb) + 10, top + 114], 10, fill=(58, 61, 69))
            d.text((x, top + 78), tb, font=f, fill=TEXT if i == 0 else MUTED)
            x += f.getlength(tb) + 40
        bx0 = W0 - 200
        d.rounded_rectangle([bx0, top + 70, W0 - 24, top + 116], 12, fill=AMBER if pressed or published else ACCENT)
        d.text((bx0 + 34, top + 78), "Publish", font=font("Inter", 28, True), fill=(20, 20, 20) if pressed or published else (255, 255, 255))
        self.exec_btn = (bx0 + 88, top + 93)
        # table
        tx0, tx1 = 28, W0 - 28
        name_w = 430
        colw = (tx1 - tx0 - 110 - name_w) / len(self.COLS)
        hy = y0 + 16
        d.rounded_rectangle([tx0, hy, tx1, hy + 54], 12, fill=(43, 45, 51))
        fh = font("Inter", 24, True)
        d.text((tx0 + 18, hy + 14), "On", font=fh, fill=MUTED)
        d.text((tx0 + 110, hy + 14), "Campaign", font=fh, fill=MUTED)
        col_x = {}
        for j, (key, lab) in enumerate(self.COLS):
            cx = tx0 + 110 + name_w + j * colw
            col_x[key] = (cx, cx + colw)
            d.text((cx + 10, hy + 14), lab, font=fh, fill=MUTED)
        rh = 84
        boxes = {}
        for i, r in enumerate(self.rows):
            p = P.get(f"row{i}", 0.0)
            ry = hy + 62 + i * rh
            boxes[f"row{i}"] = (tx0, ry, tx1, ry + rh - 8)
            if p <= 0:
                continue
            a = ease(min(1.0, p * 2.5))
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            ld.rounded_rectangle([tx0, ry, tx1, ry + rh - 8], 12, fill=(36, 38, 45, int(255 * a)))
            on = (r.get("on", True) and p >= 1.0) or published > 0.5
            k = 1.0 if on else 0.0
            sx, sy = tx0 + 18, ry + 22
            ld.rounded_rectangle([sx, sy, sx + 62, sy + 34], 17, fill=_alpha(GREEN if on else (90, 94, 104), a))
            ld.ellipse([sx + 3 + 28 * k, sy + 3, sx + 31 + 28 * k, sy + 31], fill=(255, 255, 255, int(255 * a)))
            name = str(r.get("name", ""))
            fn = font("Inter", 28, True)
            while name and fn.getlength(name) > name_w - 20:
                name = name[:-1]
            ld.text((tx0 + 110, ry + 12), name, font=fn, fill=_alpha(TEXT, a))
            status = "Active" if on else "Off"
            ld.text((tx0 + 110, ry + 46), status if not published or on else "In review", font=font("Inter", 20, True),
                    fill=_alpha(GREEN if on else MUTED, a))
            cnt = ease(min(1.0, p))
            for key, _ in self.COLS:
                pre, num, dec, suf = split_value(r.get(key, ""))
                v = fmt_value(pre, num * cnt, dec, suf, commas=num >= 1000) if num else str(r.get(key, ""))
                ld.text((col_x[key][0] + 10, ry + 24), v, font=font("Inter", 28), fill=_alpha((214, 216, 222), a))
            img.alpha_composite(layer)
        # ad preview
        ay = hy + 62 + max(1, len(self.rows)) * rh + 10
        pa = P.get("ad", 0.0)
        if self.ad.get("headline") and pa > 0 and y1 - ay > 160:
            a = ease(min(1.0, pa * 2.5))
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            ah = min(y1 - ay - 6, 250)
            dy = (1 - a) * 30
            ld.rounded_rectangle([tx0, ay + dy, tx1, ay + ah + dy], 18, fill=(250, 250, 252, int(255 * a)))
            sq = ah - 36
            ld.rounded_rectangle([tx0 + 18, ay + 18 + dy, tx0 + 18 + sq, ay + 18 + sq + dy], 12,
                                 fill=_alpha((124, 92, 255), a))
            ld.text((tx0 + 18 + sq / 2 - 34, ay + 18 + sq / 2 - 30 + dy), "AD", font=font("Inter Black", 50), fill=_alpha((255, 255, 255), a))
            tx = tx0 + 40 + sq
            ld.text((tx, ay + 20 + dy), str(self.ad.get("page") or "Your brand") + " · Sponsored", font=font("Inter", 22, True),
                    fill=_alpha((96, 100, 110), a))
            hs, hl_lines = 34, wrap_chars(str(self.ad.get("headline", "")), "Inter", 34, tx1 - tx - 24)[:2]
            yy = ay + 56 + dy
            for ln in hl_lines:
                ld.text((tx, yy), " ".join(w for w, _, _ in ln), font=font("Inter Black", hs), fill=_alpha((20, 20, 24), a))
                yy += hs * 1.2
            body = wrap_chars(str(self.ad.get("text", "")), "Inter", 24, tx1 - tx - 24)[:2]
            for ln in body:
                ld.text((tx, yy + 4), " ".join(w for w, _, _ in ln), font=font("Inter", 24), fill=_alpha((70, 74, 84), a))
                yy += 32
            cta = str(self.ad.get("cta") or "Learn more")
            fc = font("Inter", 26, True)
            cw = fc.getlength(cta) + 40
            ld.rounded_rectangle([tx1 - cw - 24, ay + ah - 66 + dy, tx1 - 24, ay + ah - 20 + dy], 10, fill=_alpha((36, 38, 45), a))
            ld.text((tx1 - cw - 4, ay + ah - 60 + dy), cta, font=fc, fill=(255, 255, 255, int(255 * a)))
            boxes["ad"] = (tx0, ay, tx1, ay + ah)
            img.alpha_composite(layer)
        # highlight boxes on rows / columns / the ad
        last_row_y = hy + 62 + max(1, len(self.rows)) * rh - 8
        for key, (a, label) in hl.items():
            if key in col_x:
                bx = (col_x[key][0], hy, col_x[key][1], last_row_y)
            elif key in boxes:
                bx = boxes[key]
            else:
                continue
            if a <= 0:
                continue
            ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle([bx[0] - 6, bx[1] - 6, bx[2] + 6, bx[3] + 6], 18,
                                                 fill=_alpha(AMBER, 0.1 * a), outline=_alpha(AMBER, a), width=5)
            img.alpha_composite(ov)
            if label:
                self._pill(img, label, bx[0], min(bx[3] + 12, y1 - 54), a)
        # bottom strip
        d = ImageDraw.Draw(img)
        d.rectangle([0, H0 - 150, W0, H0], fill=(24, 25, 29))
        d.rectangle([0, H0 - 150, W0, H0 - 110], fill=BAR)
        d.text((24, H0 - 143), "Activity", font=font("Inter", 22, True), fill=MUTED)
        if published > 0:
            cy = H0 - 68
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            ld.ellipse([24, cy - 14, 52, cy + 14], fill=_alpha(GREEN, published))
            ld.line([(31, cy), (36, cy + 6), (45, cy - 7)], fill=(20, 20, 20, int(255 * published)), width=4)
            n = sum(1 for r in self.rows)
            ld.text((70, cy - 18), f"Published {n} campaign{'s' * (n != 1)} · in review", font=font("Inter", 30, True),
                    fill=_alpha(TEXT, published))
            img.alpha_composite(layer)


SCREENS["ads"] = AdsScreen
