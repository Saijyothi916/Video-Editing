"""Captions from the creator's own script, timed by speech.

Whisper is only used for *timing*: Telugu-English speech is transcribed in English mode,
which recognises the English words (SQL terms, "salary", "department"…) reliably even
when the Telugu words come out as gibberish. Each script line is then matched to the span
of speech where it was said, by dynamic programming over:

  * words shared between the line and the transcript (Latin tokens, fuzzy),
  * how long the line should take to say (characters ÷ the speaker's measured rate),
  * pauses (a line prefers to start after a pause).

Lines can be left unmatched: those were not spoken and become on-screen cards (an
opening card before the first spoken line, an end card after the last) instead of
captions. Script markup (one line per caption line):

  [card] text        always an on-screen card, never a caption
  [challenge] text   the challenge question (shown in the Workbench, and captioned if spoken)
  [outro] text       the call-to-action line; the face goes full screen when it is said
  *word*             highlight this word in the captions (amber)
"""
from __future__ import annotations

import difflib
import re
import unicodedata

from .fonts import font_for, text_width

TAGS = ("card", "challenge", "outro", "hook")
SQL_KEYWORDS = {
    "select", "from", "where", "group", "by", "order", "having", "join", "inner", "left", "right", "outer",
    "full", "on", "as", "sum", "count", "avg", "min", "max", "distinct", "limit", "and", "or", "not", "in",
    "is", "null", "union", "insert", "update", "delete", "create", "table", "values", "into", "case", "when",
    "then", "else", "end", "like", "between", "asc", "desc", "cross", "with", "over", "partition", "rank",
    "row_number", "dense_rank", "sql", "query",
}
# words coloured amber in captions without any markup
HIGHLIGHT = {"select", "from", "where", "group", "order", "having", "join", "sum", "count", "avg", "min",
             "max", "distinct", "limit", "union", "inner"}
PAIRS = {("group", "by"), ("order", "by"), ("inner", "join"), ("left", "join"), ("right", "join"),
         ("full", "join"), ("partition", "by")}
_latin = re.compile(r"[A-Za-z][A-Za-z0-9_']*")


def _plain(t: str) -> str:
    return re.sub(r"[^\w]", "", t).lower()


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).lower()
    return re.sub(r"[^\w\u0C00-\u0C7F]+", "", t)


def latin_tokens(text: str) -> list[str]:
    return [m.group(0).lower().strip("'") for m in _latin.finditer(text)]


def parse_script(text: str) -> list[dict]:
    """Script text → lines with tags and tokens. Blank lines are ignored."""
    lines = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        tag = None
        m = re.match(r"^\[(\w+)\]\s*(.*)$", s)
        if m and m.group(1).lower() in TAGS:
            tag, s = m.group(1).lower(), m.group(2).strip()
        if not s:
            continue
        tokens = []
        for tok in s.split():
            marked = tok.startswith("*") and tok.rstrip(".,!?;:").endswith("*") and len(tok) > 2
            clean = tok.replace("*", "")
            if clean:
                tokens.append({"text": clean, "hl": marked or _plain(clean) in HIGHLIGHT})
        for i in range(1, len(tokens)):  # GROUP BY, ORDER BY, INNER JOIN …: highlight both halves
            if (_plain(tokens[i - 1]["text"]), _plain(tokens[i]["text"])) in PAIRS:
                tokens[i - 1]["hl"] = tokens[i]["hl"] = True
        lines.append({"text": " ".join(t["text"] for t in tokens), "tag": tag, "tokens": tokens,
                      "latin": latin_tokens(" ".join(t["text"] for t in tokens))})
    return lines


def _weight(line: dict) -> float:
    """Spoken length estimate in 'characters' (Telugu letters count a bit more than Latin)."""
    n = 0.0
    for ch in line["text"]:
        if ch.isspace():
            n += 0.3
        elif "\u0C00" <= ch <= "\u0C7F":
            n += 0.75  # vowel signs / virama are separate code points
        elif ch.isalnum():
            n += 1.0
    return max(1.0, n)


def _similar(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if len(a) < 3 or len(b) < 3:
        return 0.0
    r = difflib.SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.75 else 0.0


def _match_score(line: dict, words: list[dict]) -> tuple[float, int]:
    """(similarity score, number of the line's Latin words that were not heard in the span)."""
    if not line["latin"] or not words:
        return 0.0, 0
    tw = [norm(w["text"]) for w in words]
    score, missing = 0.0, 0
    for tok in line["latin"]:
        t = norm(tok)
        if not t:
            continue
        best = max((_similar(t, x) for x in tw), default=0.0)
        score += best * (1.5 if len(t) >= 4 else 0.8)
        if best == 0 and len(t) >= 3:
            missing += 1
    return score, missing


def align(lines: list[dict], words: list[dict]) -> list[dict]:
    """Match script lines to transcript words (timeline time). Returns lines with
    start/end (seconds) and spoken (bool). Lines tagged [card] are never spoken."""
    n, m = len(lines), len(words)
    out = [dict(ln, start=None, end=None, spoken=False, span=None) for ln in lines]
    if not n or not m:
        return out
    speech = sum(max(0.05, w["end"] - w["start"]) for w in words)
    total_w = sum(_weight(ln) for ln in lines if ln["tag"] != "card") or 1.0
    rate = total_w / max(1.0, speech * 1.08)  # weight per second of speech
    max_span = min(m, 80)
    NEG = -1e18
    dp = [[NEG] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    SKIP_WORD, SKIP_LINE = 0.45, 2.5
    for i in range(n + 1):
        for j in range(m + 1):
            cur = dp[i][j]
            if cur == NEG:
                continue
            if j < m and cur - SKIP_WORD > dp[i][j + 1]:  # unscripted word (retake, filler)
                dp[i][j + 1] = cur - SKIP_WORD
                back[i][j + 1] = ("w", i, j)
            if i == n:
                continue
            ln = lines[i]
            pen = SKIP_LINE * (0.4 if ln["tag"] == "card" else 1.0) + 0.15 * _weight(ln) ** 0.5
            if cur - pen > dp[i + 1][j]:  # line not spoken
                dp[i + 1][j] = cur - pen
                back[i + 1][j] = ("s", i, j)
            if ln["tag"] == "card":
                continue
            expected = _weight(ln) / rate
            gap_before = (words[j]["start"] - words[j - 1]["end"]) if 0 < j < m else 1.0
            for k in range(j + 1, min(m, j + max_span) + 1):
                dur = words[k - 1]["end"] - words[j]["start"]
                if dur > expected * 2.6 + 2:
                    break
                fit = abs(dur - expected) / max(0.6, expected)
                gap_after = (words[k]["start"] - words[k - 1]["end"]) if k < m else 1.0
                ms, missing = _match_score(ln, words[j:k])
                s = (k - j) * 0.6 + ms * 1.4 - missing * 0.5 - fit * 2.2 \
                    + 0.8 * min(gap_before, 0.8) + 0.8 * min(gap_after, 0.8)
                if cur + s > dp[i + 1][k]:
                    dp[i + 1][k] = cur + s
                    back[i + 1][k] = ("l", i, j)
    # best end: all lines placed, any number of trailing words skipped (already in dp via "w")
    i, j = n, m
    while i > 0 or j > 0:
        b = back[i][j]
        if b is None:
            break
        kind, pi, pj = b
        if kind == "l":
            out[pi].update(start=words[pj]["start"], end=words[j - 1]["end"], spoken=True, span=(pj, j))
        i, j = pi, pj
    return out


def phrase_split(tokens: list[dict], family: str, size: float, bold: bool, width: float, lines: int = 2) -> list[list[dict]]:
    """Split a line's tokens into caption phrases that fit `lines` lines of `width` px."""
    limit = width * lines * 0.92
    space = text_width("a a", family, size, bold) - text_width("aa", family, size, bold)
    phrases, cur, cur_w = [], [], 0.0
    for tok in tokens:
        w = text_width(tok["text"], font_for(tok["text"], family), size, bold)
        if cur and cur_w + space + w > limit:
            # prefer breaking after punctuation inside the current phrase
            cut = max((i for i, t in enumerate(cur[:-1]) if t["text"][-1:] in ",.;:!?"), default=None)
            if cut is not None and cut >= len(cur) // 2:
                phrases.append(cur[:cut + 1])
                cur = cur[cut + 1:]
            else:
                phrases.append(cur)
                cur = []
            cur_w = sum(text_width(t["text"], font_for(t["text"], family), size, bold) for t in cur) + space * max(0, len(cur) - 1)
        cur.append(tok)
        cur_w += (space if len(cur) > 1 else 0) + w
    if cur:
        phrases.append(cur)
    return phrases


def time_tokens(line: dict, words: list[dict]) -> list[tuple[float, float]]:
    """Start/end for each script token inside the line's span. Tokens that match a
    transcript word take its time; the others are spread by length between anchors."""
    toks = line["tokens"]
    s0, e0 = line["start"], line["end"]
    span = words[line["span"][0]:line["span"][1]] if line.get("span") else []
    anchors: dict[int, tuple[float, float]] = {}
    wi = 0
    for ti, tok in enumerate(toks):
        t = norm(tok["text"])
        if not t or not re.match(r"[a-z0-9]", t):
            continue
        for k in range(wi, min(len(span), wi + 6)):
            if _similar(t, norm(span[k]["text"])) >= 0.8:
                anchors[ti] = (span[k]["start"], span[k]["end"])
                wi = k + 1
                break
    lens = [max(1.0, _weight({"text": t["text"]})) for t in toks]
    out: list[tuple[float, float] | None] = [None] * len(toks)
    for ti, v in anchors.items():
        out[ti] = v
    # fill gaps between anchors proportionally to token length
    idx = [-1] + sorted(anchors) + [len(toks)]
    for a, b in zip(idx, idx[1:]):
        lo = s0 if a < 0 else out[a][1]
        hi = e0 if b >= len(toks) else out[b][0]
        seg = list(range(a + 1, b))
        if not seg:
            continue
        hi = max(hi, lo + 0.05 * len(seg))
        tot = sum(lens[i] for i in seg)
        t = lo
        for i in seg:
            d = (hi - lo) * lens[i] / tot
            out[i] = (t, t + d)
            t += d
    return [v or (s0, e0) for v in out]
