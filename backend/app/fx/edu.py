"""Educational explainer animations (SQL and digital marketing) for the FX engine.

They render through the same pipeline as the 51 effects (fxbake → engine.run), so they appear on the
FX track, in exports and in the exact-frame preview. Every card is drawn with Pillow in a premium dark
glass look, sits below your chin (or above your head when there is no room) and never covers your face.

Common options on every card: x, y (0–1, card centre), size (scale, default 1), accent (hex colour).
Marketing visuals are generic illustrations (no Meta logo or interface copy); numbers are the ones you
pass, or clearly example values.
"""
from __future__ import annotations

import math
import re

from PIL import Image, ImageDraw

from .engine import clamp, comp, ease_back, ease_out, effect, font, rgb

BG = (22, 24, 31, 236)
LINE = (58, 62, 74, 255)
TXT = (240, 242, 247, 255)
MUT = (150, 156, 172, 255)
VIOLET, CYAN, GREEN, AMBER, PINK, RED = (124, 92, 255), (34, 211, 238), (52, 211, 153), (251, 191, 36), (244, 114, 182), (248, 113, 113)
PAIR = [CYAN, AMBER, PINK, GREEN, VIOLET]


def _a(col, a):
    return tuple(col[:3]) + (int(255 * clamp(a)),)


def _u(c):
    return min(c.W, c.H * 0.5625) / 1080   # portrait 1080 wide → 1; landscape scales to the height


def _card(w, h, accent):
    im = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], int(34 * w / 960), fill=BG)
    d = ImageDraw.Draw(im, "RGBA")   # translucent fills blend onto the card instead of punching holes
    d.rounded_rectangle([0, 0, w - 1, h - 1], int(34 * w / 960), fill=BG, outline=_a(accent, 0.55), width=max(2, int(w / 400)))
    return im, d


def _place(c, e, im, alpha=1.0, rise=0.0):
    """Below the chin, else above the head; x/y/size options override. Never covers the face."""
    s = float(e.o.get("size") or 1.0)
    if s != 1.0:
        im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
    w, h = im.size
    if e.o.get("x") not in (None, "") or e.o.get("y") not in (None, ""):
        cx = float(e.o.get("x") or 0.5) * c.W
        cy = float(e.o.get("y") or 0.55) * c.H
        x, y = cx - w / 2, cy - h / 2
    elif c.W > c.H:  # landscape: beside you, on the side away from your face
        x = c.W * (0.74 if c.fx < c.W / 2 else 0.26) - w / 2
        y = (c.H - h) / 2
    else:
        # between your chin and the captions (which sit around 72–82% of the height); shrink to fit
        top, bottom = c.fy + c.fw * 1.3, c.H * 0.72
        room = bottom - top
        if h > room and room > h * 0.6:
            k = room / h
            im = im.resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS)
            w, h = im.size
        x = (c.W - w) / 2
        if top + h <= bottom:
            y = top
        elif c.fy - c.fw * 1.25 - h >= c.H * 0.04:
            y = c.fy - c.fw * 1.25 - h
        else:
            y = bottom - h
    comp(c, im, x, y + rise * c.H * 0.03, alpha, guard=True)


def _env(c, e):
    """Card fade in/out and a small rise."""
    a = clamp(c.lt / 0.3) * clamp((e.d - c.lt) / 0.3)
    return a, (1 - ease_out(c.lt / 0.45))


def _t(e, c):
    return clamp(c.lt / max(0.1, e.d - 0.4))


def _ph(p, a, b):
    return ease_out((p - a) / max(1e-3, b - a))


def _title(d, x, y, text, u, accent, size=30):
    d.text((x, y), text.upper(), font=font("uib", size * u), fill=_a(accent, 1.0))


def _fmt(v, dec=0):
    return f"{v:,.{dec}f}"


def _num(s, default):
    try:
        return float(str(s).replace(",", "").replace("₹", "").replace("$", "").strip())
    except Exception:
        return default


# ---------------------------------------------------------------- SQL JOIN

def _table(spec, default):
    rows = [r.strip() for r in (spec or default).replace("|", ";").split(";") if r.strip()]
    cells = [[x.strip() for x in r.split(",")] for r in rows]
    return cells[0], cells[1:]


def join_rows(a, b, on, kind="inner"):
    """(result columns, rows, match pairs) for a join of two small tables, with NULLs for outer joins."""
    (ac, ar), (bc, br) = a, b
    ai, bi = ac.index(on) if on in ac else 0, bc.index(on) if on in bc else 0
    cols = [x for x in ac] + [x for j, x in enumerate(bc) if j != bi]
    out, pairs, used_b = [], [], set()
    for i, r in enumerate(ar):
        hits = [j for j, s in enumerate(br) if s[bi] == r[ai]]
        for j in hits:
            out.append(r + [x for k, x in enumerate(br[j]) if k != bi])
            pairs.append((i, j))
            used_b.add(j)
        if not hits and kind in ("left", "full"):
            out.append(r + ["NULL"] * (len(bc) - 1))
            pairs.append((i, None))
    if kind in ("right", "full"):
        for j, s in enumerate(br):
            if j not in used_b:
                row = ["NULL"] * len(ac)
                row[ai] = s[bi]
                out.append(row + [x for k, x in enumerate(s) if k != bi])
                pairs.append((None, j))
    return cols, out, pairs


def _draw_table(d, x, y, w, cols, rows, rh, u, key=None, key_a=0.0, row_a=None, row_col=None, title=None, accent=VIOLET,
                alpha=1.0):
    n = len(cols)
    cw = w / max(1, n)
    if title:
        d.text((x, y - 34 * u), title, font=font("uib", 22 * u), fill=_a(MUT, alpha))
    d.rounded_rectangle([x, y, x + w, y + rh], int(10 * u), fill=_a((40, 43, 54), alpha))
    for k, cname in enumerate(cols):
        if key is not None and k == key and key_a > 0:
            d.rounded_rectangle([x + k * cw + 2, y + 2, x + (k + 1) * cw - 2, y + rh * (len(rows) + 1) - 2], int(8 * u),
                                outline=_a(AMBER, key_a), width=max(2, int(3 * u)), fill=_a(AMBER, 0.10 * key_a))
        d.text((x + k * cw + 10 * u, y + rh / 2), str(cname)[:12], font=font("uib", 20 * u), fill=_a(TXT, alpha), anchor="lm")
    for i, r in enumerate(rows):
        a = 1.0 if row_a is None else row_a[i]
        if a <= 0:
            continue
        yy = y + rh * (i + 1)
        col = row_col[i] if row_col else None
        if col is not None:
            d.rounded_rectangle([x, yy + 2, x + w, yy + rh - 2], int(8 * u), fill=_a(col, 0.18 * a))
            d.rectangle([x, yy + 4, x + 5 * u, yy + rh - 4], fill=_a(col, a))
        for k, v in enumerate(r):
            grey = v == "NULL"
            d.text((x + k * cw + 10 * u, yy + rh / 2), str(v)[:12],
                   font=font("mono" if grey else "uim", (18 if grey else 20) * u), fill=_a(MUT if grey else TXT, a), anchor="lm")
        d.line([(x, yy), (x + w, yy)], fill=LINE, width=1)


@effect("sql-join", "two tables slide in, the matching keys light up and join, the result table builds under the query")
def fx_sql_join(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), VIOLET)
    kind = str(e.o.get("type") or "inner").lower().replace(" join", "")
    a = _table(e.o.get("a"), "id,name,dept_id;1,Ravi,10;2,Anu,20;3,Kiran,30;4,Divya,10")
    b = _table(e.o.get("b"), "dept_id,dept;10,Sales;20,IT;40,HR")
    on = str(e.o.get("on") or next((x for x in a[0] if x in b[0]), a[0][0]))
    an, bn = str(e.o.get("a_name") or "employees"), str(e.o.get("b_name") or "departments")
    cols, res, pairs = join_rows(a, b, on, kind)
    res, pairs = res[:6], pairs[:6]
    query = e.o.get("query") or f"SELECT * FROM {an} {kind.upper()} JOIN {bn} ON {an}.{on} = {bn}.{on};"
    p = _t(e, c)
    rh = 40 * u
    W = 980 * u
    th = rh * (1 + max(len(a[1]), len(b[1])))
    H = 110 * u + 40 * u + th + 70 * u + rh * (1 + len(res)) + 34 * u
    im, d = _card(W, H, accent)
    # query, typed
    # the query, typed; split onto two lines (before JOIN / ON) when it is long
    qf = font("mono", 20 * u)
    qlines = [query]
    if qf.getlength(query) > W - 80 * u:
        cut = max(query.find(" ON "), 0) or max(query.find(" JOIN "), 0)
        qlines = [query[:cut].strip(), query[cut:].strip()] if cut else [query]
    while max(qf.getlength(x) for x in qlines) > W - 80 * u and qf.size > 8:
        qf = font("mono", qf.size - 1)
    n_show = int(len(query) * _ph(p, 0.0, 0.22))
    d.rounded_rectangle([24 * u, 22 * u, W - 24 * u, 92 * u], int(14 * u), fill=(14, 15, 20, 255))
    used = 0
    for k, ln in enumerate(qlines):
        part = ln[: max(0, n_show - used)]
        used += len(ln) + 1
        yy = 57 * u if len(qlines) == 1 else (42 + k * 30) * u
        d.text((40 * u, yy), part, font=qf, fill=_a(CYAN, 1), anchor="lm")
    # tables
    tw = (W - 72 * u) / 2
    ty = 150 * u
    ka, kb = a[0].index(on) if on in a[0] else 0, b[0].index(on) if on in b[0] else 0
    pa = _ph(p, 0.12, 0.26)
    pb = _ph(p, 0.18, 0.32)
    key_a = _ph(p, 0.32, 0.4)
    colors_a = [None] * len(a[1])
    colors_b = [None] * len(b[1])
    match = _ph(p, 0.4, 0.55)
    for k, (i, j) in enumerate(pairs):
        if i is not None and j is not None and match > 0:
            colors_a[i] = colors_a[i] or PAIR[j % len(PAIR)]
            colors_b[j] = PAIR[j % len(PAIR)]
    if pa > 0:
        _draw_table(d, 24 * u, ty, tw, a[0], a[1], rh, u, ka, key_a, [pa] * len(a[1]), colors_a, an, alpha=pa)
    if pb > 0:
        _draw_table(d, 48 * u + tw, ty, tw, b[0], b[1], rh, u, kb, key_a, [pb] * len(b[1]), colors_b, bn, alpha=pb)
    # link lines between matching rows
    if match > 0:
        for i, j in pairs:
            if i is None or j is None:
                continue
            col = PAIR[j % len(PAIR)]
            y1 = ty + rh * (i + 1.5)
            y2 = ty + rh * (j + 1.5)
            x1, x2 = 24 * u + tw, 48 * u + tw
            d.line([(x1 - 6 * u, y1), (x1 + 12 * u * match, (y1 + y2) / 2), (x2 + 6 * u, y2)], fill=_a(col, match), width=max(2, int(3 * u)))
    # result table, one row at a time
    ry = ty + th + 70 * u
    pr = clamp((p - 0.55) / 0.35)
    if pr > 0:
        row_a = [clamp(pr * len(res) - k) for k in range(len(res))]
        row_c = [PAIR[j % len(PAIR)] if j is not None else (120, 124, 140) for (_, j) in pairs]
        _draw_table(d, 24 * u, ry, W - 48 * u, cols, res, rh, u, None, 0, row_a, row_c,
                    f"Result · {kind.upper()} JOIN · {len(res)} rows")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


# ---------------------------------------------------------------- Meta Ads: structure, objectives, location

@effect("ads-structure", "Campaign → Ad set → Ad: three cards light up in turn with what you set at each level")
def fx_ads_structure(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), VIOLET)
    levels = [("Campaign", "Objective", ["Awareness · Traffic", "Leads · Sales"], VIOLET),
              ("Ad set", "Who sees it", ["Location · Age", "Budget · Placements"], CYAN),
              ("Ad", "What they see", ["Video / image", "Text · CTA"], PINK)]
    focus = str(e.o.get("focus") or "").lower().replace(" ", "")
    fi = {"campaign": 0, "adset": 1, "ad": 2}.get(focus)
    p = _t(e, c)
    W, H = 990 * u, 430 * u
    im, d = _card(W, H, accent)
    _title(d, 30 * u, 24 * u, str(e.o.get("title") or "How an ad is built"), u, accent, 24)
    nw = (W - 60 * u - 2 * 48 * u) / 3
    for k, (name, sub, lines, col) in enumerate(levels):
        q = _ph(p, 0.08 + k * 0.22, 0.26 + k * 0.22)
        if q <= 0:
            continue
        on = (fi == k) or (fi is None and p >= 0.08 + k * 0.22)
        x = 30 * u + k * (nw + 48 * u)
        y = 80 * u + (1 - q) * 30 * u
        d.rounded_rectangle([x, y, x + nw, y + 310 * u], int(22 * u), fill=_a(col, 0.16 if on else 0.06),
                            outline=_a(col, (1.0 if on else 0.4) * q), width=max(2, int(3 * u)))
        d.ellipse([x + 20 * u, y + 22 * u, x + 70 * u, y + 72 * u], fill=_a(col, q))
        d.text((x + 45 * u, y + 47 * u), str(k + 1), font=font("uib", 26 * u), fill=(20, 20, 26, 255), anchor="mm")
        d.text((x + 20 * u, y + 100 * u), name, font=font("uib", 36 * u), fill=_a(TXT, q))
        d.text((x + 20 * u, y + 148 * u), sub, font=font("uim", 22 * u), fill=_a(col, q))
        for j, ln in enumerate(lines):
            d.text((x + 20 * u, y + 200 * u + j * 40 * u), "• " + ln, font=font("uim", 21 * u), fill=_a(MUT, q))
        if k < 2 and q >= 1:
            ax = x + nw + 8 * u
            d.polygon([(ax, y + 140 * u), (ax + 30 * u, y + 155 * u), (ax, y + 170 * u)], fill=_a(TXT, 0.8))
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


OBJECTIVES = [("Awareness", "Show your ad to as many people as possible"),
              ("Traffic", "Send people to your website or app"),
              ("Engagement", "Get likes, comments, messages, video views"),
              ("Leads", "Collect names and phone numbers"),
              ("Sales", "Get purchases on your website")]


@effect("ads-objective", "the five campaign objectives; the pointer moves down and picks the one you name")
def fx_ads_objective(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), VIOLET)
    sel = str(e.o.get("selected") or e.o.get("text") or "Leads").strip().lower()
    si = next((i for i, (n, _) in enumerate(OBJECTIVES) if n.lower() == sel), 3)
    p = _t(e, c)
    W, H = 900 * u, 120 * u + 5 * 88 * u
    im, d = _card(W, H, accent)
    _title(d, 34 * u, 28 * u, str(e.o.get("title") or "Choose a campaign objective"), u, accent, 24)
    cur = min(si, _ph(p, 0.15, 0.55) * si)            # the highlight travels down to the chosen one
    picked = _ph(p, 0.58, 0.7)
    for i, (name, desc) in enumerate(OBJECTIVES):
        q = _ph(p, 0.02 + i * 0.04, 0.16 + i * 0.04)
        y = 90 * u + i * 88 * u
        near = clamp(1 - abs(cur - i))
        chosen = i == si and picked > 0
        fill = _a(accent, 0.28 * picked) if chosen else _a((60, 64, 78), 0.5 * near)
        d.rounded_rectangle([24 * u, y, W - 24 * u, y + 76 * u], int(16 * u), fill=fill,
                            outline=_a(accent if chosen else LINE, q), width=max(2, int(2 * u)))
        cx, cy = 66 * u, y + 38 * u
        d.ellipse([cx - 16 * u, cy - 16 * u, cx + 16 * u, cy + 16 * u], outline=_a(TXT, q), width=max(2, int(3 * u)))
        if chosen:
            k = ease_back(picked)
            d.ellipse([cx - 9 * u * k, cy - 9 * u * k, cx + 9 * u * k, cy + 9 * u * k], fill=_a(accent, 1))
        d.text((100 * u, y + 24 * u), name, font=font("uib", 28 * u), fill=_a(TXT, q), anchor="lm")
        d.text((100 * u, y + 56 * u), desc, font=font("uim", 19 * u), fill=_a(MUT, q), anchor="lm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("ads-location", "location targeting: India, then the state, then the city with a radius; the audience shrinks as you narrow")
def fx_ads_location(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), VIOLET)
    country = str(e.o.get("country") or "India")
    state = str(e.o.get("state") or "Telangana")
    city = str(e.o.get("city") or "Hyderabad")
    radius = _num(e.o.get("radius"), 10)
    level = str(e.o.get("level") or e.o.get("text") or "city").lower()
    lv = 0 if level in ("country", country.lower()) else 1 if level in ("state", state.lower()) else 2
    p = _t(e, c)
    W, H = 960 * u, 640 * u
    im, d = _card(W, H, accent)
    _title(d, 34 * u, 28 * u, str(e.o.get("title") or "Location targeting"), u, accent, 24)
    mx0, my0, mx1, my1 = 30 * u, 80 * u, 600 * u, 610 * u
    steps = [_ph(p, 0.05, 0.25), _ph(p, 0.3, 0.5), _ph(p, 0.55, 0.75)]
    reach = [1.0, 0.32, 0.07]
    names = [country, state, f"{city} + {radius:g} km"]
    # country: a large soft shape; state: a region inside; city: a pin with its radius ring
    d.rounded_rectangle([mx0, my0, mx1, my1], int(120 * u), fill=_a(CYAN, 0.10 * steps[0]),
                        outline=_a(CYAN, (1.0 if lv == 0 else 0.5) * steps[0]), width=max(2, int(3 * u)))
    d.text((mx0 + 30 * u, my0 + 26 * u), country, font=font("uib", 26 * u), fill=_a(CYAN, steps[0]))
    if lv >= 1 and steps[1] > 0:
        sx0, sy0, sx1, sy1 = mx0 + 150 * u, my0 + 150 * u, mx0 + 470 * u, my0 + 430 * u
        d.rounded_rectangle([sx0, sy0, sx1, sy1], int(70 * u), fill=_a(AMBER, 0.14 * steps[1]),
                            outline=_a(AMBER, (1.0 if lv == 1 else 0.6) * steps[1]), width=max(2, int(3 * u)))
        d.text((sx0 + 24 * u, sy0 + 18 * u), state, font=font("uib", 24 * u), fill=_a(AMBER, steps[1]))
    if lv >= 2 and steps[2] > 0:
        px, py = mx0 + 330 * u, my0 + 320 * u
        rr = (40 + 50 * min(1.0, radius / 40)) * u * ease_out(steps[2])
        pulse = 1 + 0.06 * math.sin(c.lt * 6)
        d.ellipse([px - rr * pulse, py - rr * pulse, px + rr * pulse, py + rr * pulse], fill=_a(PINK, 0.2 * steps[2]),
                  outline=_a(PINK, steps[2]), width=max(2, int(3 * u)))
        k = ease_back(steps[2])
        d.ellipse([px - 12 * u * k, py - 12 * u * k, px + 12 * u * k, py + 12 * u * k], fill=_a(PINK, 1))
        d.text((px, py - rr - 22 * u), f"{city} · {radius:g} km", font=font("uib", 22 * u), fill=_a(TXT, steps[2]), anchor="mm")
    # right side: what is selected and how big the audience gets
    lx = 630 * u
    d.text((lx, 100 * u), "Selected", font=font("uim", 20 * u), fill=MUT)
    cur = max(i for i in range(3) if i <= lv and steps[i] > 0.5) if steps[0] > 0.5 else 0
    d.text((lx, 130 * u), names[cur], font=font("uib", 28 * u), fill=TXT)
    d.text((lx, 210 * u), "Audience size", font=font("uim", 20 * u), fill=MUT)
    for i in range(lv + 1):
        if steps[i] <= 0:
            continue
        y = 250 * u + i * 80 * u
        col = [CYAN, AMBER, PINK][i]
        d.text((lx, y), names[i].split(" + ")[0], font=font("uim", 19 * u), fill=_a(TXT, steps[i]))
        d.rounded_rectangle([lx, y + 30 * u, lx + 290 * u, y + 52 * u], int(10 * u), fill=(44, 47, 58, 255))
        d.rounded_rectangle([lx, y + 30 * u, lx + max(14 * u, 290 * u * reach[i] * ease_out(steps[i])), y + 52 * u],
                            int(10 * u), fill=_a(col, 1))
    note = str(e.o.get("note") or "Smaller area: fewer, more local people")
    d.text((lx, 520 * u), note[:34], font=font("uim", 18 * u), fill=MUT)
    d.text((lx, 548 * u), note[34:68], font=font("uim", 18 * u), fill=MUT)
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


# ---------------------------------------------------------------- metrics

@effect("ctr-funnel", "100 dots for your impressions, the clicked ones light up, then CTR = clicks ÷ impressions")
def fx_ctr_funnel(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), GREEN)
    imp = _num(e.o.get("impressions"), 1000)
    clk = _num(e.o.get("clicks"), 25)
    ctr = 100 * clk / max(1.0, imp)
    p = _t(e, c)
    W, H = 900 * u, 620 * u
    im, d = _card(W, H, accent)
    _title(d, 34 * u, 28 * u, str(e.o.get("title") or "Click-through rate (CTR)"), u, accent, 24)
    lit = max(1, round(ctr)) if ctr > 0 else 0
    gs, gap = 36 * u, 10 * u
    gx, gy = 40 * u, 90 * u
    pi, pc = _ph(p, 0.0, 0.3), _ph(p, 0.35, 0.6)
    order = sorted(range(100), key=lambda k: (k * 37) % 100)
    lit_set = set(order[:lit])
    for k in range(100):
        r, q = divmod(k, 10)
        if k / 100 > pi:
            continue
        on = k in lit_set and pc > 0
        x, y = gx + q * (gs + gap), gy + r * (gs + gap)
        d.ellipse([x, y, x + gs, y + gs], fill=_a(accent, 1) if on else (66, 70, 84, 255))
    rx = 540 * u
    d.text((rx, 110 * u), "Impressions", font=font("uim", 22 * u), fill=MUT)
    d.text((rx, 140 * u), _fmt(imp * pi), font=font("uib", 52 * u), fill=TXT)
    d.text((rx, 240 * u), "Clicks", font=font("uim", 22 * u), fill=MUT)
    d.text((rx, 270 * u), _fmt(clk * pc), font=font("uib", 52 * u), fill=_a(accent, 1))
    pf = _ph(p, 0.65, 0.85)
    if pf > 0:
        d.text((rx, 380 * u), "CTR = Clicks ÷ Impressions", font=font("uim", 20 * u), fill=_a(MUT, pf))
        d.text((rx, 410 * u), f"{ctr * pf:.1f}%", font=font("uib", 76 * u), fill=_a(TXT, pf))
    d.text((40 * u, H - 44 * u), "each dot = 1% of the people who saw the ad", font=font("uim", 18 * u), fill=MUT)
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("roas", "ad spend and revenue bars grow, then ROAS = revenue ÷ spend")
def fx_roas(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), GREEN)
    cur = str(e.o.get("currency") or "₹")
    spend = _num(e.o.get("spend"), 5000)
    rev = _num(e.o.get("revenue"), 20000)
    p = _t(e, c)
    W, H = 900 * u, 560 * u
    im, d = _card(W, H, accent)
    _title(d, 34 * u, 28 * u, str(e.o.get("title") or "Return on ad spend (ROAS)"), u, accent, 24)
    base = 470 * u
    top = max(spend, rev, 1)
    for k, (lab, val, col, x) in enumerate([("Ad spend", spend, RED, 80 * u), ("Revenue", rev, accent, 300 * u)]):
        q = _ph(p, 0.05 + k * 0.2, 0.35 + k * 0.2)
        h = (base - 140 * u) * val / top * q
        d.rounded_rectangle([x, base - h, x + 150 * u, base], int(16 * u), fill=_a(col, 1))
        d.text((x + 75 * u, base - h - 30 * u), cur + _fmt(val * q), font=font("uib", 28 * u), fill=TXT, anchor="mm")
        d.text((x + 75 * u, base + 34 * u), lab, font=font("uim", 22 * u), fill=MUT, anchor="mm")
    pf = _ph(p, 0.62, 0.82)
    if pf > 0:
        d.text((540 * u, 200 * u), "ROAS = Revenue ÷ Spend", font=font("uim", 22 * u), fill=_a(MUT, pf))
        d.text((540 * u, 236 * u), f"{rev / max(spend, 1) * pf:.1f}x", font=font("uib", 96 * u), fill=_a(TXT, pf))
        d.text((540 * u, 360 * u), f"{cur}1 spent → {cur}{rev / max(spend, 1):.1f} back", font=font("uim", 22 * u), fill=_a(accent, pf))
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


METRICS = {
    "cpm": ("Cost per 1,000 impressions (CPM)", "Spend ÷ Impressions × 1,000", lambda o: o["spend"] / max(1, o["impressions"]) * 1000, True),
    "cpc": ("Cost per click (CPC)", "Spend ÷ Clicks", lambda o: o["spend"] / max(1, o["clicks"]), True),
    "ctr": ("Click-through rate (CTR)", "Clicks ÷ Impressions × 100", lambda o: o["clicks"] / max(1, o["impressions"]) * 100, False),
    "cvr": ("Conversion rate", "Conversions ÷ Clicks × 100", lambda o: o["conversions"] / max(1, o["clicks"]) * 100, False),
    "cpl": ("Cost per lead (CPL)", "Spend ÷ Leads", lambda o: o["spend"] / max(1, o["conversions"]), True),
    "roas": ("Return on ad spend (ROAS)", "Revenue ÷ Spend", lambda o: o["revenue"] / max(1, o["spend"]), False),
}


@effect("metric-card", "a formula card for CPM, CPC, CTR, conversion rate, CPL or ROAS, with your numbers counting in")
def fx_metric_card(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), AMBER)
    key = str(e.o.get("metric") or e.o.get("text") or "cpc").lower().strip()
    key = key if key in METRICS else "cpc"
    title, formula, fn, money = METRICS[key]
    cur = str(e.o.get("currency") or "₹")
    o = {"spend": _num(e.o.get("spend"), 2000), "impressions": _num(e.o.get("impressions"), 40000),
         "clicks": _num(e.o.get("clicks"), 800), "conversions": _num(e.o.get("conversions") or e.o.get("leads"), 40),
         "revenue": _num(e.o.get("revenue"), 9000)}
    val = fn(o)
    p = _t(e, c)
    W, H = 900 * u, 400 * u
    im, d = _card(W, H, accent)
    _title(d, 34 * u, 28 * u, title, u, accent, 24)
    q = _ph(p, 0.05, 0.35)
    d.text((34 * u, 90 * u), f"{key.upper()} = {formula}", font=font("uib", 30 * u), fill=_a(TXT, q))
    used = [k for k in ("spend", "impressions", "clicks", "conversions", "revenue") if k in formula.lower() or
            (k == "conversions" and ("lead" in formula.lower() or "conversion" in formula.lower()))]
    for j, k in enumerate(used[:2]):
        qq = _ph(p, 0.3 + j * 0.12, 0.5 + j * 0.12)
        lab = {"conversions": "Leads" if key == "cpl" else "Conversions"}.get(k, k.capitalize())
        v = (cur if k in ("spend", "revenue") else "") + _fmt(o[k] * qq)
        d.text((34 * u + j * 300 * u, 160 * u), lab, font=font("uim", 20 * u), fill=_a(MUT, qq))
        d.text((34 * u + j * 300 * u, 188 * u), v, font=font("uib", 40 * u), fill=_a(TXT, qq))
    pf = _ph(p, 0.62, 0.85)
    if pf > 0:
        s = (cur if money else "") + (f"{val * pf:,.2f}" if val < 100 else _fmt(val * pf)) + ("%" if key in ("ctr", "cvr") else "x" if key == "roas" else "")
        d.rounded_rectangle([34 * u, 270 * u, W - 34 * u, 370 * u], int(18 * u), fill=_a(accent, 0.18 * pf))
        d.text((W / 2, 320 * u), f"{key.upper()} = {s}", font=font("uib", 52 * u), fill=_a(TXT, pf), anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("ads-funnel", "a marketing funnel builds: awareness, consideration, conversion")
def fx_ads_funnel(c, e):
    u = _u(c)
    accent = rgb(e.o.get("accent"), VIOLET)
    stages = [x.strip() for x in str(e.o.get("text") or "Awareness::Reach, video views|Consideration::Traffic, engagement|Conversion::Leads, sales").split("|") if x.strip()][:4]
    p = _t(e, c)
    W, H = 900 * u, 120 * u + len(stages) * 120 * u
    im, d = _card(W, H, accent)
    _title(d, 34 * u, 28 * u, str(e.o.get("title") or "The ad funnel"), u, accent, 24)
    cols = [CYAN, VIOLET, PINK, GREEN]
    for i, s in enumerate(stages):
        name, _, sub = s.partition("::")
        q = _ph(p, 0.05 + i * 0.22, 0.3 + i * 0.22)
        if q <= 0:
            continue
        y = 90 * u + i * 120 * u
        inset = 40 * u + i * 70 * u
        x0, x1 = inset, W - inset
        d.polygon([(x0, y), (x1, y), (x1 - 35 * u, y + 100 * u), (x0 + 35 * u, y + 100 * u)], fill=_a(cols[i % 4], 0.9 * q))
        d.text((W / 2, y + 36 * u), name, font=font("uib", 32 * u), fill=_a((16, 16, 22), q), anchor="mm")
        d.text((W / 2, y + 72 * u), sub, font=font("uim", 20 * u), fill=_a((16, 16, 22), q), anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("ai-image", "a picture (generated online from your words, or your own) in a glass card with a slow camera move; full screen behind the text in text videos")
def fx_ai_image(c, e):
    from .engine import cached
    path = str(e.o.get("image") or "")
    if not path:
        return
    try:
        src = cached(e, "src", lambda: Image.open(path).convert("RGB"))
    except Exception:
        return
    p = clamp(c.lt / max(0.1, e.d))
    motion = str(e.o.get("motion") or ["zoom-in", "pan-left", "zoom-out", "pan-right"][int(abs(hash(path)) % 4)])
    spin = motion == "spin"   # 3D object spin: the card turns like a coin (width follows cos)
    z = {"zoom-in": 1.0 + 0.12 * p, "zoom-out": 1.12 - 0.12 * p}.get(motion, 1.08)
    dx = {"pan-left": 0.5 - p, "pan-right": p - 0.5}.get(motion, 0.0)
    full = str(e.o.get("full") or "") in ("1", "true", "yes")
    if full:
        W, H = c.W, c.H
    else:
        u = _u(c)
        W, H = int(820 * u * float(e.o.get("size") or 1.0)), int(820 * u * float(e.o.get("size") or 1.0) * 0.75)
    # cover the box at zoom z, then slide the window for the pan
    sc = max(W / src.width, H / src.height) * z
    rw, rh = int(src.width * sc), int(src.height * sc)
    big = cached(e, ("big", rw, rh), lambda: src.resize((rw, rh), Image.BILINEAR)) if motion.startswith("pan") else src.resize((rw, rh), Image.BILINEAR)
    ox = (rw - W) / 2 + dx * (rw - W) * 0.9
    oy = (rh - H) / 2
    frame = big.crop((int(ox), int(oy), int(ox) + W, int(oy) + H)).convert("RGBA")
    al = clamp(c.lt / 0.35) * clamp((e.d - c.lt) / 0.35)
    if full:
        dim = Image.new("RGBA", frame.size, (0, 0, 0, int(255 * float(e.o.get("dim") or 0.28))))
        frame.alpha_composite(dim)
        comp(c, frame, 0, 0, al)
        return
    if spin:
        k = abs(math.cos(math.pi * 2 * p * float(e.o.get("turns") or 1)))
        frame = frame.resize((max(2, int(W * max(0.04, k))), H), Image.BILINEAR)
        W = frame.width
    r = int(36 * max(W, 200) / 820)
    mask = Image.new("L", frame.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], r, fill=255)
    frame.putalpha(mask)
    card = Image.new("RGBA", (W + 8, H + 8), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle([0, 0, W + 7, H + 7], r + 4, fill=(255, 255, 255, 70))
    card.alpha_composite(frame, (4, 4))
    if e.o.get("text"):
        d = ImageDraw.Draw(card, "RGBA")
        f = font("uib", 26 * W / 820)
        label = str(e.o.get("text"))[:40]
        tw = f.getlength(label)
        d.rounded_rectangle([20, H - 70 * W / 820, 44 + tw, H - 20 * W / 820], 16, fill=(15, 16, 22, 200))
        d.text((32, H - 45 * W / 820), label, font=f, fill=TXT, anchor="lm")
    _place(c, e, card, al, (1 - ease_out(c.lt / 0.45)))


# ---------------------------------------------------------------- motion graphics (reel animation library)

def _items(e, default):
    return [x.strip() for x in str(e.o.get("text") or default).split("|") if x.strip()]


def _pairs(e, default):
    out = []
    for it in _items(e, default):
        name, _, v = it.rpartition(",") if "," in it else it.rpartition(" ")
        try:
            out.append((name.strip() or it, float(v.replace("%", "").replace("K", "000"))))
        except ValueError:
            out.append((it, 0.0))
    return out


@effect("donut", "a ring fills to a percentage while the number counts up")
def fx_donut(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), CYAN)
    pct = _num(e.o.get("value") or e.o.get("to"), 68)
    p = _t(e, c)
    W, H = 620 * u, 640 * u
    im, d = _card(W, H, accent)
    _title(d, 30 * u, 26 * u, str(e.o.get("title") or "Share"), u, accent, 24)
    cx, cy, r = W / 2, 340 * u, 210 * u
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(52, 56, 68, 255), width=int(44 * u))
    q = ease_out(p / 0.75)
    if q > 0:
        d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * pct / 100 * q, fill=_a(accent, 1), width=int(44 * u))
    d.text((cx, cy), f"{pct * q:.0f}%", font=font("uib", 96 * u), fill=TXT, anchor="mm")
    if e.o.get("label"):
        d.text((cx, H - 50 * u), str(e.o.get("label"))[:30], font=font("uim", 24 * u), fill=MUT, anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("bar-chart", "bars rise from zero one after another, values counting up")
def fx_bar_chart(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), VIOLET)
    bars = _pairs(e, "Jan,20|Feb,35|Mar,50|Apr,80")[:6]
    p = _t(e, c)
    W, H = 900 * u, 560 * u
    im, d = _card(W, H, accent)
    _title(d, 30 * u, 26 * u, str(e.o.get("title") or "Growth"), u, accent, 24)
    top = max(v for _, v in bars) or 1
    bw = (W - 80 * u) / len(bars)
    base = H - 70 * u
    for k, (name, v) in enumerate(bars):
        q = ease_out((p - k * 0.1) / 0.45)
        x = 40 * u + k * bw + bw * 0.15
        h = (base - 120 * u) * v / top * q
        d.rounded_rectangle([x, base - h, x + bw * 0.7, base], int(12 * u), fill=_a(PAIR[k % len(PAIR)] if e.o.get("multi") else accent, 1))
        if q > 0:
            d.text((x + bw * 0.35, base - h - 24 * u), f"{v * q:,.0f}", font=font("uib", 24 * u), fill=TXT, anchor="mm")
        d.text((x + bw * 0.35, base + 30 * u), name[:8], font=font("uim", 22 * u), fill=MUT, anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("line-chart", "the line travels from left to right, a dot rides its tip")
def fx_line_chart(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), GREEN)
    pts = _pairs(e, "W1,2|W2,3|W3,3.5|W4,5|W5,7.5|W6,12")[:12]
    p = _t(e, c)
    W, H = 900 * u, 520 * u
    im, d = _card(W, H, accent)
    _title(d, 30 * u, 26 * u, str(e.o.get("title") or "Over time"), u, accent, 24)
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    x0, x1, y0, y1 = 50 * u, W - 50 * u, H - 70 * u, 100 * u
    xy = [(x0 + (x1 - x0) * k / max(1, len(pts) - 1), y0 - (y0 - y1) * (v - lo) / max(1e-6, hi - lo)) for k, (_, v) in enumerate(pts)]
    for g in range(4):
        yy = y1 + (y0 - y1) * g / 3
        d.line([(x0, yy), (x1, yy)], fill=(50, 54, 66, 255), width=1)
    q = ease_inout_(p / 0.8) * (len(xy) - 1)
    k = int(q)
    path = xy[:k + 1]
    if k + 1 < len(xy):
        f = q - k
        path.append((xy[k][0] + (xy[k + 1][0] - xy[k][0]) * f, xy[k][1] + (xy[k + 1][1] - xy[k][1]) * f))
    if len(path) > 1:
        d.line(path, fill=_a(accent, 1), width=int(7 * u), joint="curve")
    tx, ty = path[-1]
    d.ellipse([tx - 12 * u, ty - 12 * u, tx + 12 * u, ty + 12 * u], fill=_a(TXT, 1))
    for k2, (name, _) in enumerate(pts):
        d.text((xy[k2][0], y0 + 30 * u), name[:5], font=font("uim", 20 * u), fill=MUT, anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


def ease_inout_(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


@effect("count-up", "a big number climbs to its final value")
def fx_count_up(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), AMBER)
    raw = str(e.o.get("to") or e.o.get("text") or "10K")
    m = re.match(r"^([^\d]*)([\d,.]+)(.*)$", raw)
    pre, num, suf = (m.group(1), float(m.group(2).replace(",", "")), m.group(3)) if m else ("", 0.0, raw)
    dec = len(m.group(2).split(".")[1]) if m and "." in m.group(2) else 0
    p = _t(e, c)
    W, H = 760 * u, 340 * u
    im, d = _card(W, H, accent)
    q = ease_out(p / 0.8)
    d.text((W / 2, 150 * u), f"{pre}{num * q:,.{dec}f}{suf}", font=font("uib", 140 * u), fill=TXT, anchor="mm")
    d.text((W / 2, 270 * u), str(e.o.get("label") or "followers")[:30], font=font("uim", 30 * u), fill=_a(accent, 1), anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("table-highlight", "a table appears and its rows light up one by one (great for WHERE filters)")
def fx_table_highlight(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), AMBER)
    cols, rows = _table(e.o.get("table"), "name,dept,salary;Ravi,Sales,50000;Anu,IT,70000;Kiran,Sales,45000;Divya,HR,40000;Teja,IT,65000")
    rows = rows[:7]
    want = [int(x) - 1 for x in str(e.o.get("rows") or "").replace(" ", "").split(",") if x.isdigit()] or list(range(len(rows)))
    p = _t(e, c)
    rh = 46 * u
    W, H = 900 * u, 120 * u + rh * (1 + len(rows))
    im, d = _card(W, H, accent)
    _title(d, 30 * u, 26 * u, str(e.o.get("title") or "Table"), u, accent, 24)
    lit = clamp((p - 0.15) / 0.7) * len(want)
    colors = [accent if (k in want and want.index(k) < lit) else None for k in range(len(rows))]
    _draw_table(d, 30 * u, 86 * u, W - 60 * u, cols, rows, rh, u, None, 0, [1.0] * len(rows), colors)
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("code-reveal", "code appears one line at a time, the newest line highlighted")
def fx_code_reveal(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), CYAN)
    lines = [x for x in str(e.o.get("text") or "SELECT dept,\n  SUM(salary) AS total\nFROM employees\nGROUP BY dept;").replace("\\n", "\n").split("\n")][:10]
    p = _t(e, c)
    lh = 52 * u
    W, H = 920 * u, 100 * u + lh * len(lines)
    im, d = _card(W, H, accent)
    for k, col in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
        d.ellipse([30 * u + k * 30 * u, 26 * u, 46 * u + k * 30 * u, 42 * u], fill=col + (255,))
    shown = clamp(p / 0.75) * len(lines)
    f = font("mono", 28 * u)
    for k, ln in enumerate(lines):
        a = clamp(shown - k)
        if a <= 0:
            continue
        y = 70 * u + k * lh
        if k == int(min(shown, len(lines) - 0.01)):
            d.rounded_rectangle([20 * u, y - 6 * u, W - 20 * u, y + lh - 10 * u], int(8 * u), fill=_a(accent, 0.14))
        d.text((40 * u, y), f"{k + 1:>2}", font=f, fill=_a(MUT, a))
        d.text((110 * u, y), ln[:48], font=f, fill=_a(TXT, a))
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("flowchart", "boxes and arrows appear step by step (processes, funnels)")
def fx_flowchart(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), VIOLET)
    steps = _items(e, "Post a reel|People watch|They follow|They buy")[:5]
    p = _t(e, c)
    bh, gap = 92 * u, 46 * u
    W, H = 760 * u, 60 * u + len(steps) * (bh + gap)
    im, d = _card(W, H, accent)
    for k, st in enumerate(steps):
        q = ease_out((p - k * (0.8 / len(steps))) / 0.25)
        if q <= 0:
            continue
        y = 40 * u + k * (bh + gap) + (1 - q) * 20 * u
        col = PAIR[k % len(PAIR)]
        d.rounded_rectangle([90 * u, y, W - 90 * u, y + bh], int(20 * u), fill=_a(col, 0.22 * q), outline=_a(col, q), width=max(2, int(3 * u)))
        d.text((W / 2, y + bh / 2), st[:26], font=font("uib", 32 * u), fill=_a(TXT, q), anchor="mm")
        if k < len(steps) - 1 and q >= 1:
            ax, ay = W / 2, y + bh + 6 * u
            d.line([(ax, ay), (ax, ay + gap - 14 * u)], fill=_a(TXT, 0.8), width=max(2, int(4 * u)))
            d.polygon([(ax - 12 * u, ay + gap - 18 * u), (ax + 12 * u, ay + gap - 18 * u), (ax, ay + gap - 4 * u)], fill=_a(TXT, 0.8))
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("cursor-click", "a pointer glides to a button and presses it (software demos)")
def fx_cursor_click(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), VIOLET)
    label = str(e.o.get("text") or "Publish")[:18]
    p = _t(e, c)
    W, H = 760 * u, 380 * u
    im, d = _card(W, H, accent)
    bx0, by0, bx1, by1 = W / 2 - 170 * u, 150 * u, W / 2 + 170 * u, 250 * u
    pressed = p > 0.55
    d.rounded_rectangle([bx0, by0, bx1, by1], int(50 * u), fill=_a(accent if pressed else (70, 74, 92), 1))
    d.text((W / 2, (by0 + by1) / 2), ("✓ " if p > 0.7 else "") + label, font=font("uib", 40 * u), fill=TXT, anchor="mm")
    q = ease_inout_(p / 0.5)
    cx = 60 * u + (W / 2 + 40 * u - 60 * u) * q
    cy = H - 40 * u + (210 * u - (H - 40 * u)) * q
    if 0.5 < p < 0.75:
        rr = 60 * u * (p - 0.5) / 0.25
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=_a(TXT, 1 - (p - 0.5) / 0.25), width=max(2, int(4 * u)))
    s_ = 1.0 if not (0.5 < p < 0.6) else 0.85
    pts = [(0, 0), (0, 52), (14, 40), (24, 62), (33, 58), (23, 37), (42, 37)]
    d.polygon([(cx + x * u * s_, cy + y * u * s_) for x, y in pts], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255))
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("shape-morph", "one shape changes smoothly into another (link two ideas)")
def fx_shape_morph(c, e):
    u = _u(c); accent = rgb(e.o.get("accent"), PINK)
    a_lab, _, b_lab = str(e.o.get("text") or "Idea|Result").partition("|")
    p = _t(e, c)
    W, H = 760 * u, 560 * u
    im, d = _card(W, H, accent)
    q = ease_inout_((p - 0.2) / 0.5)
    cx, cy, R = W / 2, 250 * u, 170 * u
    n = 120
    pts = []
    for k in range(n):
        ang = 2 * math.pi * k / n
        circle = (math.cos(ang), math.sin(ang))
        # a star with 5 points
        rs = 1.0 if (k // (n // 10)) % 2 == 0 else 0.5
        frac = (k % (n // 10)) / (n // 10)
        rs = 1.0 - 0.5 * abs(math.sin(math.pi * (k % (n // 5)) / (n // 5)))
        star = (math.cos(ang) * rs, math.sin(ang) * rs)
        x = circle[0] + (star[0] - circle[0]) * q
        y = circle[1] + (star[1] - circle[1]) * q
        pts.append((cx + x * R, cy + y * R))
    col = tuple(int(CYAN[i] + (accent[i] - CYAN[i]) * q) for i in range(3))
    d.polygon(pts, fill=_a(col, 0.9))
    d.text((W / 2, H - 70 * u), (a_lab if q < 0.5 else b_lab).strip()[:20], font=font("uib", 40 * u), fill=TXT, anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


@effect("logo-reveal", "your logo (or initials) builds itself: ring draws, mark pops, name slides in")
def fx_logo_reveal(c, e):
    from .engine import cached
    u = _u(c); accent = rgb(e.o.get("accent"), VIOLET)
    name = str(e.o.get("text") or "Your brand")[:24]
    p = _t(e, c)
    W, H = 760 * u, 520 * u
    im, d = _card(W, H, accent)
    cx, cy, r = W / 2, 210 * u, 130 * u
    q1 = ease_out(p / 0.4)
    d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * q1, fill=_a(accent, 1), width=int(12 * u))
    q2 = ease_back(clamp((p - 0.3) / 0.3))
    path = str(e.o.get("image") or "")
    if q2 > 0:
        if path:
            try:
                logo = cached(e, "logo", lambda: Image.open(path).convert("RGBA"))
                sz = max(1, int(r * 1.4 * q2))
                lg = logo.copy(); lg.thumbnail((sz, sz))
                im.alpha_composite(lg, (int(cx - lg.width / 2), int(cy - lg.height / 2)))
            except Exception:
                path = ""
        if not path:
            ini = "".join(w[0] for w in name.split()[:2]).upper() or "B"
            d.text((cx, cy), ini, font=font("uib", int(110 * u * max(0.05, q2))), fill=TXT, anchor="mm")
    q3 = ease_out(clamp((p - 0.55) / 0.3))
    if q3 > 0:
        d.text((cx + (1 - q3) * 60 * u, 420 * u), name, font=font("uib", 48 * u), fill=_a(TXT, q3), anchor="mm")
    al, rise = _env(c, e)
    _place(c, e, im, al, rise)


EDU = ["sql-join", "ads-structure", "ads-objective", "ads-location", "ctr-funnel", "roas", "metric-card", "ads-funnel", "ai-image", "donut", "bar-chart", "line-chart",
       "count-up", "table-highlight", "code-reveal", "flowchart", "cursor-click", "shape-morph", "logo-reveal"]
