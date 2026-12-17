"""Retake and slip detection on timed transcript words (timeline time).

Finds the three problems the SQL-Reel workflow checks before cutting:
  * repeated phrases: the same 1–4 words said twice in a row (a restarted sentence);
  * stretched words: a short word held far longer than speech normally allows ("sooo…");
  * long pauses mid-thought: silence over 1.2 s where the sentence has not ended.

Each issue carries a suggested cut range. Nothing is cut automatically: the editor shows
the list and the creator decides.
"""
from __future__ import annotations

import re


def _n(t: str) -> str:
    return re.sub(r"[^\w]", "", t.lower())


def find_issues(words: list[dict], pause: float = 1.2) -> list[dict]:
    issues: list[dict] = []
    toks = [_n(w["text"]) for w in words]
    i = 0
    while i < len(words):
        hit = False
        for n in (4, 3, 2, 1):
            if i + 2 * n > len(words):
                continue
            a, b = toks[i:i + n], toks[i + n:i + 2 * n]
            if not all(a) or a != b:
                continue
            if n == 1 and len(a[0]) < 2:
                continue
            first, second = words[i], words[i + n]
            if second["start"] - first["start"] > 6:
                continue
            issues.append({"type": "repeat", "start": first["start"], "end": words[i + 2 * n - 1]["end"],
                           "text": " ".join(w["text"] for w in words[i:i + 2 * n]),
                           "note": f"“{' '.join(w['text'] for w in words[i:i + n])}” said twice: keep the second take",
                           "cut": [round(first["start"], 3), round(second["start"], 3)]})
            i += n
            hit = True
            break
        if hit:
            continue
        w = words[i]
        dur = w["end"] - w["start"]
        limit = max(1.1, 0.11 * len(toks[i]) + 0.6)
        if toks[i] and dur > limit:
            issues.append({"type": "stretched", "start": w["start"], "end": w["end"], "text": w["text"],
                           "note": f"“{w['text']}” held for {dur:.1f}s", "cut": None})
        if i + 1 < len(words):
            gap = words[i + 1]["start"] - w["end"]
            ended = w["text"].rstrip()[-1:] in ".?!"
            if gap > pause and not ended:
                issues.append({"type": "pause", "start": w["end"], "end": words[i + 1]["start"],
                               "text": f"{w['text']} … {words[i + 1]['text']}",
                               "note": f"{gap:.1f}s pause in the middle of a sentence",
                               "cut": [round(w["end"] + 0.15, 3), round(words[i + 1]["start"] - 0.15, 3)]})
        i += 1
    issues.sort(key=lambda x: x["start"])
    return issues
