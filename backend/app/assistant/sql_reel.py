"""The SQL Interview Reel template: one operation that turns a talking-head recording plus
a question, example tables and a query into the split-screen Workbench Reel.

  * runs the query on the example tables (SQLite, in memory) to get the real result grid;
  * times every Workbench event to the speech (English-mode transcript):
      question card until the first table/SQL word, tables when named, columns highlighted
      when spoken, query typed word-by-word as it is said, keyword boxes + labels while
      explained (the Workbench grows), Execute when "execute/run/result" is said, the
      challenge card, and the outro on "comment" (or the [outro] script line);
  * layout: face in the top 40% (panel framed on the face, nothing over it), Workbench
    below, face full screen with a slow push-in after the outro;
  * natural look (no grade, denoise, sharpening or background effects: resize only),
    the Reel voice chain, −14 LUFS / −1 dBTP, script captions in the caption band.

Times are stored in source seconds of the recording (`events.asset`), so later trims keep
everything in sync.
"""
from __future__ import annotations

import copy
import csv
import io
import re
import sqlite3

from ..captions import script as sc
from ..render.timeline import layout, map_words, total_duration
from ..render.workbench import DEFAULT_WORKBENCH
from ..schema import DEFAULT_COLOR, make_item
from .ops import (Ctx, add_transitions, ensure_analysis, keywords_above_head, op, set_caption_style,
                  zoom_on_keywords)
from . import reel_ops

LABELS = {
    "SELECT": "columns to show", "FROM": "which table", "WHERE": "filters rows", "GROUP BY": "one row per group",
    "ORDER BY": "sorts the result", "HAVING": "filters groups", "SUM": "adds up each group", "COUNT": "counts rows",
    "AVG": "average per group", "MIN": "smallest value", "MAX": "largest value", "JOIN": "matches rows from 2 tables",
    "INNER JOIN": "only matching rows", "LEFT JOIN": "all left rows + matches", "ON": "the match condition",
    "AS": "a new column name", "DISTINCT": "removes duplicates", "LIMIT": "first N rows",
}
# how a keyword may come out of an English-mode transcript
SPOKEN = {"SUM": {"sum", "some"}, "COUNT": {"count"}, "AVG": {"average", "avg"}, "WHERE": {"where"},
          "GROUP BY": {"group"}, "ORDER BY": {"order"}, "HAVING": {"having"}, "JOIN": {"join", "joined", "joins"},
          "INNER JOIN": {"inner"}, "LEFT JOIN": {"left"}, "ON": set(), "SELECT": {"select"}, "FROM": set(),
          "DISTINCT": {"distinct"}, "LIMIT": {"limit"}, "MAX": {"max", "maximum"}, "MIN": {"min", "minimum"}}
# Optional extras on top of the PDF workflow. Face-changing ones are off by default: that
# workflow found grading/denoise/smoothing made the face look unnatural.
DEFAULT_EXTRAS = {
    "voiceDenoise": "ai",        # off | light | strong | ai (RNNoise; falls back to strong)
    "echo": 0.0,                 # 0..1 room-echo reduction (expander)
    "captionStyle": "sqlreel",   # any caption preset; sqlreel = Inter 900, 58 px, amber keywords
    "captionAnimation": "pop",   # phrase | pop | bounce | slide | fade | word | karaoke | typewriter
    "floatingKeywords": True,    # key phrases float above your head in the face panel
    "punchIns": True,            # quick zooms on your face on emphasised words
    "stickers": True,            # arrow pointing at the result grid
    "transitions": True,         # short dissolves on cuts (retakes removed, outro)
    "sfx": True,                 # keyboard typing, Execute click and result-row ticks
    "videoDenoise": 0,           # 0..100 (off by default: keeps the face as recorded)
    "look": "none",              # colour look (off by default)
    "backgroundBlur": False,     # blur behind you in the face panel (MediaPipe)
}
EXECUTE_WORDS = {"execute", "executed", "run", "running", "result", "results", "output"}
OUTRO_WORDS = {"comment", "comments"}


# ------------------------------------------------------------------ tables + query

def parse_table(name: str, text: str) -> dict:
    """CSV (or tab/pipe separated) text → {"name", "columns", "rows"}; numbers become numbers."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError(f"Table {name or '?'} has no data")
    delim = "\t" if "\t" in raw.splitlines()[0] else "|" if "|" in raw.splitlines()[0] else ","
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(raw), delimiter=delim) if any(c.strip() for c in r)]
    cols, body = rows[0], rows[1:]

    def num(v: str):
        try:
            return int(v)
        except ValueError:
            try:
                return float(v)
            except ValueError:
                return v
    return {"name": name.strip(), "columns": cols, "rows": [[num(v) for v in r] + [""] * (len(cols) - len(r)) for r in body]}


def run_query(tables: list[dict], query: str) -> dict:
    """Execute the query on the example tables in an in-memory SQLite database."""
    db = sqlite3.connect(":memory:")
    try:
        for t in tables:
            cols = ", ".join(f'"{c}"' for c in t["columns"])
            db.execute(f'CREATE TABLE "{t["name"]}" ({cols})')
            db.executemany(f'INSERT INTO "{t["name"]}" VALUES ({", ".join("?" * len(t["columns"]))})', t["rows"])
        cur = db.execute(query.strip().rstrip(";"))
        columns = [d[0] for d in cur.description or []]
        rows = [[(round(v, 2) if isinstance(v, float) else v) for v in r] for r in cur.fetchall()]
        return {"columns": columns, "rows": rows, "error": None}
    except sqlite3.Error as e:
        return {"columns": [], "rows": [], "error": f"Error: {e}"}
    finally:
        db.close()


def keyword_spans(query: str) -> list[tuple[str, int, int]]:
    """(KEYWORD, start char, end char) for the explainable keywords in the query, in order."""
    out = []
    for m in re.finditer(r"\b(GROUP\s+BY|ORDER\s+BY|INNER\s+JOIN|LEFT\s+JOIN|JOIN|WHERE|HAVING|SUM|COUNT|AVG|MIN|MAX|ON|DISTINCT|LIMIT)\b",
                         query, re.IGNORECASE):
        kw = re.sub(r"\s+", " ", m.group(1).upper())
        out.append((kw, m.start(), m.end()))
    return out


# ------------------------------------------------------------------ speech matching

def _n(t: str) -> str:
    return re.sub(r"[^\w]", "", t.lower())


def _finds(words: list[dict], options: set[str], after: float = -1.0, before: float = 1e9) -> list[float]:
    out = []
    for w in words:
        if after <= w["start"] < before:
            t = _n(w["text"])
            if t and any(t == o or (len(o) >= 5 and sc._similar(t, o) >= 0.8) for o in options):
                out.append(w["start"])
    return out


def _forms(name: str) -> set[str]:
    n = _n(name)
    forms = {n, n.rstrip("s"), n + "s", n.replace("_", "")}
    if "_" in name:
        forms |= {_n(p) for p in name.split("_") if len(p) > 3}
    return {f for f in forms if f}


def plan_events(words: list[dict], wb: dict, script_lines: list[dict] | None, total: float) -> dict:
    """Event times in timeline seconds from the spoken words."""
    tables, query = wb["tables"], wb["query"]
    # the question card (thumbnail) stays until a table is named, else until "select"
    first_tab = min((t for tb in tables for t in _finds(words, _forms(tb["name"]))), default=None)
    first_sel = min(_finds(words, {"select"}), default=None)
    first = first_tab if first_tab is not None else first_sel
    card_end = max(2.5, first - 0.1) if first is not None else min(4.0, total * 0.2)
    # outro: [outro] script line, else the last "comment"
    outro = None
    lines = script_lines or []
    for ln in lines:
        if ln.get("tag") == "outro" and ln.get("spoken"):
            outro = ln["start"]
    if outro is None:
        c = _finds(words, OUTRO_WORDS, after=total * 0.5)
        outro = c[-1] - 0.15 if c else None
    limit = outro if outro is not None else total
    tab_at = []
    for i, tb in enumerate(tables):
        f = _finds(words, _forms(tb["name"]), after=card_end - 0.5, before=limit)
        tab_at.append(max(card_end, f[0] - 0.1) if f else card_end + 0.6 * i)
    # typing: anchor query words to when they are said, starting at the first spoken "select"
    sel = _finds(words, {"select"}, after=max(tab_at or [card_end]), before=limit)
    type_start = sel[0] - 0.05 if sel else max(tab_at or [card_end]) + 1.0
    keys, cursor = [], type_start
    for m in re.finditer(r"[A-Za-z_][A-Za-z0-9_]*", query):
        tok = m.group(0)
        opts = {_n(tok)} | (SPOKEN.get(tok.upper(), set()))
        if tok.upper() in ("BY", "ON", "AS", "FROM") or len(_n(tok)) < 3:
            continue
        hit = _finds(words, opts, after=cursor + 0.05, before=min(limit, cursor + 6.0))
        if hit:
            keys.append([m.start(), hit[0]])
            cursor = hit[0]
    # keep typing readable: at most ~22 characters per second
    n = len(query)
    type_end = max(cursor + 0.8, type_start + n / 22.0)
    if keys:
        keys = [k for k in keys if type_start < k[1] < type_end]
    # column highlights while the tables are on screen (before typing)
    hls = []
    for ti, tb in enumerate(tables):
        for col in tb["columns"]:
            f = _finds(words, _forms(col), after=tab_at[ti] + 0.2, before=type_start)
            if f:
                hls.append({"kind": "column", "table": ti, "column": col, "start": f[0], "end": f[0] + 1.6, "label": None})
    # keyword explanations after typing: box + label on the spoken keyword
    expl_end = limit
    kws = keyword_spans(query)
    used = set()
    for kw, a, b in kws:
        if kw in used:
            continue
        opts = SPOKEN.get(kw, {_n(kw)})
        if not opts:
            continue
        f = _finds(words, opts, after=type_end - 0.3, before=expl_end)
        if f:
            used.add(kw)
            label = (wb.get("labels") or {}).get(kw) or LABELS.get(kw)
            hls.append({"kind": "keyword", "text": kw, "chars": [a, b], "start": f[0], "end": f[0] + 2.2, "label": label})
    kh = sorted([h for h in hls if h["kind"] == "keyword"], key=lambda h: h["start"])
    for x, y in zip(kh, kh[1:]):  # one keyword box at a time
        x["end"] = min(x["end"], y["start"] - 0.05)
    grow = [[kh[0]["start"] - 0.3, kh[-1]["end"] + 0.2]] if kh else []
    after_expl = max([type_end] + [h["end"] for h in kh])
    ex = _finds(words, EXECUTE_WORDS, after=type_end - 0.2, before=limit)
    execute = ex[0] if ex else after_expl + 0.6
    if outro is not None:
        execute = min(execute, outro - 1.5)
    challenge = None
    if wb.get("challenge"):
        for ln in lines:
            if ln.get("tag") == "challenge" and ln.get("spoken"):
                challenge = ln["start"]
        if challenge is None and outro is not None:
            challenge = max(execute + 2.5, outro - 4.0)
        if challenge is not None and outro is not None and challenge >= outro:
            challenge = None
    return {"card_end": card_end, "tables": tab_at, "type_start": type_start, "type_end": type_end, "keys": keys,
            "highlights": sorted(hls, key=lambda h: h["start"]), "grow": grow, "execute": execute,
            "challenge": challenge, "outro": outro}


STOP = {"the", "and", "for", "with", "that", "this", "your", "you", "are", "was", "will", "from", "have", "has",
        "into", "about", "what", "when", "then", "they", "them", "our", "can", "how", "its", "it's", "just", "also",
        "every", "here", "there", "these", "those", "very", "more", "most", "some", "each", "first", "second", "third"}


def _ending(words, wb, lines, total):
    """outro (the [outro] line or the last "comment") and challenge times, shared by all screens."""
    outro = None
    for ln in lines or []:
        if ln.get("tag") == "outro" and ln.get("spoken"):
            outro = ln["start"]
    if outro is None:
        c = _finds(words, OUTRO_WORDS, after=total * 0.5)
        outro = c[-1] - 0.15 if c else None
    challenge = None
    if wb.get("challenge"):
        for ln in lines or []:
            if ln.get("tag") == "challenge" and ln.get("spoken"):
                challenge = ln["start"]
        if challenge is None and outro is not None:
            challenge = max(0.0, outro - 4.0)
    return outro, challenge


def _mentions(words, text: str, after: float, before: float) -> list[float]:
    """Times a label is said: its longest meaningful word (fuzzy)."""
    toks = [t for t in re.findall(r"[A-Za-z][A-Za-z0-9]+", text or "") if t.lower() not in STOP and len(t) >= 3]
    if not toks:
        return []
    key = max(toks, key=len)
    return _finds(words, _forms(key), after=after, before=before)


def plan_chat(words, wb, lines, total) -> dict:
    """AI chat: the prompt types as you say it, Send, the answer streams, phrases light up."""
    prompt, answer = wb.get("prompt") or "", wb.get("answer") or ""
    outro, challenge = _ending(words, wb, lines, total)
    limit = min(x for x in (outro, challenge, total) if x is not None)
    toks = [(m.start(), m.group(0)) for m in re.finditer(r"[A-Za-z][A-Za-z0-9']+", prompt)
            if m.group(0).lower() not in STOP and len(m.group(0)) >= 4]
    # typing starts at the earliest of the prompt's first words to be said
    first = min((f[0] for _, tok in toks[:4] if (f := _finds(words, _forms(tok), after=0.5, before=limit))), default=None)
    card_end = max(2.5, (first if first is not None else min(4.0, total * 0.2)) - 0.3)
    type_start, keys, cursor = card_end + 0.1, [], card_end
    for ci, tok in toks:
        hit = _finds(words, _forms(tok), after=cursor + 0.05, before=min(limit, cursor + 4.0))
        if hit:
            keys.append([ci, hit[0]])
            cursor = hit[0]
    type_end = max(cursor + 0.6, type_start + len(prompt) / 24.0)
    keys = [k for k in keys if type_start < k[1] < type_end]
    sends = _finds(words, {"send", "enter", "submit", "ask", "asked", "answer", "reply", "response"},
                   after=type_end - 0.3, before=limit)
    execute = min(sends[0] if sends else type_end + 0.7, limit - 1.5)
    a0 = execute + 0.9
    answer_end = min(limit - 0.6, a0 + max(1.5, len(answer) / 38.0))
    hls, used = [], set()
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9'-]+", answer):
        w = m.group(0)
        if w.lower() in STOP or len(w) < 5 or w.lower() in used:
            continue
        shown = a0 + (answer_end - a0) * m.end() / max(1, len(answer))  # a phrase lights up once it is on screen
        f = _finds(words, _forms(w), after=shown, before=limit)
        if f:
            used.add(w.lower())
            hls.append({"kind": "phrase", "text": w, "chars": [m.start(), m.end()], "start": f[0], "end": f[0] + 2.0})
        if len(hls) >= 4:
            break
    hls.sort(key=lambda h: h["start"])
    for x, y in zip(hls, hls[1:]):
        x["end"] = min(x["end"], y["start"] - 0.05)
    grow = [[hls[0]["start"] - 0.3, hls[-1]["end"] + 0.2]] if hls else []
    return {"card_end": card_end, "type_start": type_start, "type_end": type_end, "keys": keys, "execute": execute,
            "answer_end": answer_end, "highlights": hls, "grow": grow, "challenge": challenge, "outro": outro, "tables": []}


def _element_plan(words, wb, lines, total, elements: list[tuple[str, str]]) -> dict:
    """Dashboard / ads: each element appears when its label is said, later mentions box it."""
    outro, challenge = _ending(words, wb, lines, total)
    limit = min(x for x in (outro, challenge, total) if x is not None)
    firsts = [min(_mentions(words, lab, 0.5, limit), default=None) for _, lab in elements]
    known = [f for f in firsts if f is not None]
    card_end = max(2.5, (min(known) if known else min(4.0, total * 0.2)) - 0.2)
    at, last = {}, card_end
    for (eid, _), f in zip(elements, firsts):
        t = max(card_end, f - 0.1) if f is not None else last + 0.7
        at[eid] = t
        last = max(last, t)
    hls = []
    for eid, lab in elements:
        later = [x for x in _mentions(words, lab, at[eid] + 2.0, limit) if x > last + 0.5]
        if later:
            hls.append({"kind": "element", "target": eid, "start": later[0], "end": later[0] + 2.2, "label": None})
    hls.sort(key=lambda h: h["start"])
    for x, y in zip(hls, hls[1:]):
        x["end"] = min(x["end"], y["start"] - 0.05)
    grow = [[hls[0]["start"] - 0.3, hls[-1]["end"] + 0.2]] if hls else []
    return {"card_end": card_end, "elements": at, "highlights": hls, "grow": grow, "challenge": challenge, "outro": outro,
            "limit": limit, "last": last, "tables": []}


def plan_dashboard(words, wb, lines, total) -> dict:
    els = [(f"kpi{i}", k.get("label", "")) for i, k in enumerate((wb.get("kpis") or [])[:4])]
    if (wb.get("chart") or {}).get("values"):
        els.append(("chart", wb["chart"].get("label", "")))
    if (wb.get("bars") or {}).get("items"):
        els.append(("bars", wb["bars"].get("label", "")))
    ev = _element_plan(words, wb, lines, total, els)
    if wb.get("insight"):
        ev["insight"] = min(ev["limit"] - 0.8, max(ev["last"] + 1.5, max([h["end"] for h in ev["highlights"]] or [0])))
    return ev


def plan_ads(words, wb, lines, total) -> dict:
    els = [(f"row{i}", c.get("name", "")) for i, c in enumerate((wb.get("campaigns") or [])[:4])]
    if (wb.get("ad") or {}).get("headline"):
        els.append(("ad", "ad creative " + wb["ad"]["headline"]))
    ev = _element_plan(words, wb, lines, total, els)
    # column call-outs: "budget", "results", "cost per result"
    for key, opts in (("budget", {"budget", "budgets"}), ("results", {"results", "result", "conversions"}),
                      ("cpr", {"cost", "cpa", "cpc"})):
        f = _finds(words, opts, after=ev["last"] + 0.3, before=ev["limit"])
        if f:
            ev["highlights"].append({"kind": "element", "target": key, "start": f[0], "end": f[0] + 2.0, "label": None})
    ev["highlights"].sort(key=lambda h: h["start"])
    for x, y in zip(ev["highlights"], ev["highlights"][1:]):
        x["end"] = min(x["end"], y["start"] - 0.05)
    hl = ev["highlights"]
    ev["grow"] = [[hl[0]["start"] - 0.3, hl[-1]["end"] + 0.2]] if hl else []
    pub = _finds(words, {"publish", "published", "launch", "launched", "live", "submit"}, after=ev["last"], before=ev["limit"])
    ev["execute"] = pub[0] if pub else max(ev["last"] + 2.0, max([h["end"] for h in hl] or [0]) + 0.4)
    if ev["execute"] >= ev["limit"] - 0.5:
        ev["execute"] = max(ev["last"] + 0.8, ev["limit"] - 1.5)
    return ev


def to_source(placed, ev: dict) -> dict:
    """Timeline-time events → source-time events of the recording."""
    def s(t):
        if t is None:
            return None
        r = reel_ops.timeline_to_source(placed, t)
        return round(r[1], 3) if r else None
    aid = None
    if placed:
        aid = placed[0].clip["assetId"]
    out = {"asset": aid}
    for k in ("card_end", "type_start", "type_end", "execute", "challenge", "outro", "answer_end", "insight"):
        out[k] = s(ev.get(k))
    out["tables"] = [s(x) for x in ev.get("tables", [])]
    out["keys"] = [[c, s(t)] for c, t in ev.get("keys", [])]
    out["grow"] = [[s(a), s(b)] for a, b in ev.get("grow", [])]
    out["elements"] = {k: s(v) for k, v in (ev.get("elements") or {}).items()}
    out["highlights"] = [{**h, "start": s(h["start"]), "end": s(h["end"])} for h in ev["highlights"]]
    return out


# ------------------------------------------------------------------ layout

def panel_framing(p: dict, split: float) -> int:
    """Put the face in the top panel: fully visible, chin clear, centred."""
    n = 0
    for c in p["tracks"]["main"]["clips"]:
        a = p["assets"].get(c["assetId"]) or {}
        faces = (a.get("analysis") or {}).get("faces") or {}
        med = faces.get("median")
        c["transform"].update(fit="panel", panel={"y": 0.0, "h": split}, scale=1.0, x=0.0, y=0.0)
        if med and faces.get("coverage", 0) >= 0.2:
            # face box centre slightly below the panel centre so there is headroom above the hair
            c["enhance"]["reframe"] = {"cx": round(med["cx"], 4), "cy": round(med["cy"] + med["h"] * 0.08, 4), "zoom": 1.0}
            n += 1
    return n


@op("sql_reel", "SQL Interview Reel: face on top, MySQL-Workbench screen below with the query typed in sync, "
    "results, keyword explanations, challenge and follow card; natural look and Reel voice chain.",
    {"question": "interview question shown from frame 0", "tables": "[{name, csv}] example tables",
     "query": "the SQL query", "challenge": "challenge question for viewers (optional)",
     "follow": "follow card text", "handle": "@handle", "script": "your script (optional, for captions)",
     "split": "face panel height (default 0.40)", "model": "whisper size for timing (optional)",
     "extras": f"optional extras, keys: {list(DEFAULT_EXTRAS)}"})
def sql_reel(ctx: Ctx, p: dict, question: str = "", tables: list | None = None, query: str = "",
             challenge: str = "", follow: str | None = None, handle: str = "", script: str | None = None,
             split: float = 0.40, grow: float = 0.65, model: str | None = None, labels: dict | None = None,
             extras: dict | None = None, screen: str | None = None, prompt: str | None = None,
             answer: str | None = None, title: str | None = None, kpis: list | None = None, chart: dict | None = None,
             bars: dict | None = None, insight: str | None = None, campaigns: list | None = None,
             ad: dict | None = None, theme: str | None = None, greeting: str | None = None,
             placeholder: str | None = None, suggestions: list | None = None) -> dict:
    if not p["tracks"]["main"]["clips"]:
        raise ValueError("Add your recording to the timeline first.")
    old = p.get("workbench") or {}
    wb = {**DEFAULT_WORKBENCH, **copy.deepcopy(old)}
    if tables is not None:
        wb["tables"] = [t if "columns" in t else parse_table(t.get("name", f"table{i + 1}"), t.get("csv", ""))
                        for i, t in enumerate(tables)]
    for k, v in (("question", question), ("query", query), ("challenge", challenge), ("handle", handle)):
        if v:
            wb[k] = v
    if follow is not None:
        wb["follow"] = follow
    if labels:
        wb["labels"] = labels
    wb.update(enabled=True, split=float(split), grow=float(grow))
    if screen:
        wb["screen"] = screen
    kind = wb.get("screen") or "sql"
    for k, v in (("prompt", prompt), ("answer", answer), ("kpis", kpis), ("chart", chart), ("bars", bars),
                 ("insight", insight), ("campaigns", campaigns), ("ad", ad), ("theme", theme), ("greeting", greeting),
                 ("placeholder", placeholder), ("suggestions", suggestions)):
        if v is not None:
            wb[k] = v
    if title is not None:
        wb["title"] = title
    if kind == "sql":
        if not wb["query"].strip():
            raise ValueError("Type the SQL query for the Workbench.")
        wb["result"] = run_query(wb["tables"], wb["query"])
        ctx.log.append(f"Ran the query on the example tables: {len(wb['result']['rows'])} row(s)"
                       if not wb["result"]["error"] else f"The query failed on the example tables: {wb['result']['error']}")
    elif kind in ("chat", "chat-mobile"):
        if not (wb.get("prompt") or "").strip() or not (wb.get("answer") or "").strip():
            raise ValueError("Write the prompt you type and the answer the assistant gives.")
    elif kind == "dashboard":
        if not wb.get("kpis") and not (wb.get("chart") or {}).get("values"):
            raise ValueError("Add at least one KPI or a chart for the dashboard.")
    elif kind == "ads":
        if not wb.get("campaigns"):
            raise ValueError("Add at least one campaign row.")
    else:
        raise ValueError(f"Unknown screen {kind!r}")

    # 1. natural look: resize only
    p["settings"].update(aspect="9:16", width=1080, height=1920, fps=30)
    for c in p["tracks"]["main"]["clips"]:
        c["color"] = copy.deepcopy(DEFAULT_COLOR)
        c["enhance"].update(stabilize=0)
        c["background"]["mode"] = "none"
        c["speed"] = 1.0
        c["transition"] = None
    # undo an earlier run's outro split
    clips = p["tracks"]["main"]["clips"]
    merged = []
    for c in clips:
        if merged and c.get("_outro") and merged[-1]["assetId"] == c["assetId"] and abs(merged[-1]["out"] - c["in"]) < 1e-3:
            merged[-1]["out"] = c["out"]
            continue
        c.pop("_outro", None)
        merged.append(c)
    p["tracks"]["main"]["clips"] = merged
    p["tracks"]["effects"]["items"] = [e for e in p["tracks"]["effects"]["items"] if e.get("auto") != "sql_reel"]

    # 2. captions from the script (also gives [outro]/[challenge] line times)
    ctx.p1, outer_p1 = ctx.p0 + (ctx.p1 - ctx.p0) * 0.6, ctx.p1
    if script or (p.get("script") or {}).get("text"):
        p = reel_ops.script_captions(ctx, p, script=script, style="sqlreel", model=model)
    else:
        reel_ops.ensure_timing(ctx, p, model)
        set_caption_style(ctx, p, "sqlreel")
    ctx.p0, ctx.p1 = ctx.p1, outer_p1

    # the Workbench question card is the opening card: unspoken opening lines go on it
    sdoc = p.get("script") or {}
    if sdoc.get("opening"):
        wb["hook"] = " ".join(sdoc["opening"])
        p["tracks"]["text"]["items"] = [t for t in p["tracks"]["text"]["items"] if t.get("role") != "opening"]

    # 3. face framing in the top panel
    ctx.progress(0.1, "Measuring the face")
    ensure_analysis(ctx, p)
    framed = panel_framing(p, float(split))
    ctx.log.append("Face framed in the top panel" if framed else "No face found: the top panel shows the centre of the frame")

    # 4. event timing from the speech
    # speech words (English-mode Whisper) plus the timed script words: a keyword the
    # recogniser misheard is still found where the script says it was spoken
    words = reel_ops.timing_words(p) + [dict(w, src="script") for w in map_words(p)]
    words.sort(key=lambda w: w["start"])
    total = total_duration(p)
    planner = {"sql": plan_events, "chat": plan_chat, "chat-mobile": plan_chat, "dashboard": plan_dashboard, "ads": plan_ads}[kind]
    ev = planner(words, wb, (p.get("script") or {}).get("lines"), total)

    # 5. outro: split at the outro moment, face full screen with a slow push-in
    placed = layout(p)
    if ev["outro"] is not None and ev["outro"] < total - 0.5:
        t = ev["outro"]
        for pl in placed:
            if pl.start + 0.2 < t < pl.end - 0.2:
                c = pl.clip
                cut = c["in"] + (t - pl.start) * c["speed"]
                b = copy.deepcopy(c)
                b.update(id=c["id"] + "_o", _outro=True, transition=None)
                b["in"], c["out"] = cut, cut
                b["transform"]["fit"] = "fill"
                rf = c["enhance"].get("reframe")
                if rf:
                    b["enhance"]["reframe"] = {"cx": rf["cx"], "cy": rf["cy"] - 0.04, "zoom": 1.0}
                p["tracks"]["main"]["clips"].insert(pl.index + 1, b)
                break
        p["tracks"]["effects"]["items"].append(make_item("effects", type="zoomIn", start=t, duration=max(0.5, total - t),
                                                         amount=1.15, x=0.5, y=0.4, auto="sql_reel"))
        ctx.log.append(f"Outro at {t:.1f}s: Workbench slides away, face goes full screen")
    wb["events"] = to_source(layout(p), ev)
    p["workbench"] = wb
    x = {**DEFAULT_EXTRAS, **(old.get("extras") or {}), **(extras or {})}
    wb["extras"] = x

    # 6. Reel voice chain (noise removal level and echo reduction from the extras), loudness
    p["audio"]["voice"].update(preset="reel", denoise=x["voiceDenoise"], dereverb=float(x["echo"]))
    p["audio"]["normalize"].update(enabled=True, target=-14.0, truePeak=-1.0)
    apply_extras(ctx, p, x)
    n_hl = sum(1 for h in ev["highlights"] if h["kind"] == "keyword")
    if kind == "sql":
        ctx.log.append(f"Workbench timed to your speech: {len(wb['tables'])} table(s), query typed "
                       f"{ev['type_start']:.1f}–{ev['type_end']:.1f}s, {n_hl} keyword explanation(s), Execute at {ev['execute']:.1f}s")
    elif kind in ("chat", "chat-mobile"):
        ctx.log.append(f"AI chat timed to your speech: prompt typed {ev['type_start']:.1f}–{ev['type_end']:.1f}s, sent at "
                       f"{ev['execute']:.1f}s, answer streams until {ev['answer_end']:.1f}s, {len(ev['highlights'])} phrase highlight(s)")
    else:
        ctx.log.append(f"{'Dashboard' if kind == 'dashboard' else 'Ads screen'} timed to your speech: "
                       f"{len(ev['elements'])} element(s) appear as you name them, {len(ev['highlights'])} call-out(s)"
                       + (f", Publish at {ev['execute']:.1f}s" if kind == "ads" else ""))
    return p


def apply_extras(ctx: Ctx, p: dict, x: dict) -> None:
    """Captions, animations, effects and optional looks on top of the SQL Reel layout."""
    wb = p["workbench"]
    outro_t = resolve_outro(p)
    # captions: style + animation, always in the band inside the Workbench
    if x["captionStyle"] and x["captionStyle"] != p["captions"]["style"].get("preset"):
        set_caption_style(ctx, p, x["captionStyle"])
    st = p["captions"]["style"]
    st["animation"] = x["captionAnimation"] or st.get("animation", "phrase")
    st["position"] = 0.87
    st["size"] = min(float(st["size"]), 80)
    st["lines"] = 2
    if st.get("mode") != "phrases":
        st["maxChars"] = min(int(st.get("maxChars") or 22), 30)
    # short dissolves on cuts (keeps the speech continuous: 0.12 s on same-take cuts)
    if x["transitions"] and len(p["tracks"]["main"]["clips"]) > 1:
        add_transitions(ctx, p, type="fade", duration=0.3, jump_cuts=True)
    # animated key phrases above the head (face panel), and punch-in zooms on the face
    p["tracks"]["text"]["items"] = [t for t in p["tracks"]["text"]["items"] if t.get("auto") != "sql_reel"]
    if x["floatingKeywords"]:
        from ..render.faces import FaceLookup
        from ..render.workbench import resolve_events as _rev
        faces = FaceLookup(p, layout(p), 1080, 1920)
        for h in _rev(p).get("highlights", []):
            if h.get("kind") not in ("keyword", "phrase"):
                continue
            pos = faces.above_head(h["start"], h["start"] + 1.6, 0.035)
            x0, y0 = pos if pos else (540.0, 200.0)
            p["tracks"]["text"]["items"].append(make_item(
                "text", type="keyword", text=h["text"], start=h["start"], duration=1.8, anchor="none",
                x=round(x0 / 1080, 4), y=round(max(0.05, y0 / 1920), 4), size=64, font="Inter Black", bold=False,
                color="#FFB224", accent="#FFB224", bg="pill", bgColor="#000000", bgOpacity=0.6, outline=0, shadow=3,
                animIn="pop", animOut="fade", animDuration=0.3, emphasis="float", layer=1, auto="sql_reel"))
    p["tracks"]["effects"]["items"] = [e for e in p["tracks"]["effects"]["items"] if e.get("type") != "punchIn"]
    if x["punchIns"] and p["captions"]["words"]:
        zoom_on_keywords(ctx, p, every=6.0, amount=1.12)
        if outro_t is not None:
            p["tracks"]["effects"]["items"] = [e for e in p["tracks"]["effects"]["items"]
                                               if e.get("type") != "punchIn" or e["start"] + e["duration"] <= outro_t]
    # arrow at the result grid
    p["tracks"]["stickers"]["items"] = [s for s in p["tracks"]["stickers"]["items"] if s.get("auto") != "sql_reel"]
    from ..render.workbench import resolve_events
    ev = resolve_events(p)
    if x["stickers"] and ev.get("execute") is not None and (wb.get("result") or {}).get("rows"):
        end = min(ev["execute"] + 3.2, ev.get("challenge") or 1e9, outro_t or 1e9)
        if end - ev["execute"] > 1.2:
            p["tracks"]["stickers"]["items"].append(make_item(
                "stickers", shape="arrow", start=ev["execute"] + 0.9, duration=end - ev["execute"] - 0.9,
                x=0.8, y=0.72, size=150, rotation=180, color="#FFB224", outline="#000000", anim="point",
                direction="left", auto="sql_reel"))
    wb["sfx"] = bool(x["sfx"])
    # optional looks (off by default: the face stays as recorded)
    for c in p["tracks"]["main"]["clips"]:
        c["color"]["denoise"] = int(x["videoDenoise"] or 0)
        c["color"]["look"] = x["look"] or "none"
        c["background"]["mode"] = "blur" if x["backgroundBlur"] else "none"
    on = [k for k in ("floatingKeywords", "punchIns", "stickers", "transitions", "sfx") if x[k]]
    ctx.log.append(f"Extras: voice noise removal {x['voiceDenoise']}, captions {st['preset']}/{st['animation']}"
                   + (f", {', '.join(on)}" if on else ""))


def resolve_outro(p: dict) -> float | None:
    from ..render.workbench import resolve_events
    return resolve_events(p).get("outro")
