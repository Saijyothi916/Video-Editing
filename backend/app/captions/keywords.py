"""Pick the words worth highlighting.

A word scores higher when it carries meaning (not a stop word, longer, rarer), is a number
or amount, is a name, or is *spoken with emphasis* (louder than the speaker's average around
it, measured from the audio). Highlights are spread out so the screen never fills with colour.
"""
from __future__ import annotations

import re

import numpy as np

STOP_EN = set("""a an the and or but if then so to of in on at by for with from up down out over under about as
is am are was were be been being do does did have has had i me my mine you your yours he him his she her hers it
its we us our ours they them their theirs this that these those there here what which who whom whose when where
why how not no yes just very really also too can could will would shall should may might must let lets let's
get got go going gonna wanna like um uh okay ok yeah oh well right now then than into onto because while all
any some each every more most such only own same other again further once off both few many much one thing
things something someone dont don't im i'm youre you're its it's thats that's theres there's ive i've id i'd
ill i'll were we're theyre they're isnt isn't arent aren't wasnt wasn't""".split())
STOP_TE = set("""మరియు ఈ ఆ ఒక కూడా అని లో కి కు తో నా మా మీ నీ ఇది అది ఉంది ఉన్నారు చేసి చాలా అయితే కానీ
అంటే ఏమి ఎలా ఎందుకు నేను మీరు మనం వారు""".split())
COMMON = set("""time people way day man woman year good new first last long great little own old right big high
different small large next early young important few public bad same able make know think take see come want look
use find give tell work call try ask need feel become leave put mean keep begin seem help talk turn start show hear
play run move live believe hold bring happen write provide sit stand lose pay meet include continue set learn change
lead understand watch follow stop create speak read allow add spend grow open walk win offer remember love consider
appear buy wait serve die send expect build stay fall cut reach kill remain""".split())

_num = re.compile(r"^[\$₹€£]?\d[\d,.:]*%?[kmb]?$", re.I)


def _clean(t: str) -> str:
    return re.sub(r"[^\wఀ-౿'%$₹€£.,:-]", "", t).strip(".,:;!?\"'").lower()


def word_emphasis(audio: np.ndarray, sr: int, words: list[dict]) -> list[float]:
    """Loudness of each word relative to its neighbours (dB)."""
    lv = []
    for w in words:
        a = audio[int(w["start"] * sr): max(int(w["start"] * sr) + 1, int(w["end"] * sr))]
        lv.append(20 * np.log10(np.sqrt(np.mean(a ** 2)) + 1e-6) if len(a) else -80.0)
    lv = np.array(lv)
    out = []
    for i in range(len(words)):
        nb = lv[max(0, i - 6): i + 7]
        out.append(float(lv[i] - np.median(nb)))
    return out


def score_words(words: list[dict], emphasis: list[float] | None = None) -> list[float]:
    counts: dict[str, int] = {}
    for w in words:
        counts[_clean(w["text"])] = counts.get(_clean(w["text"]), 0) + 1
    scores = []
    for i, w in enumerate(words):
        raw = w["text"].strip()
        t = _clean(raw)
        if not t or t in STOP_EN or t in STOP_TE:
            scores.append(0.0)
            continue
        s = 1.0
        if _num.match(t) or any(ch.isdigit() for ch in t):
            s += 2.5
        if any(c in raw for c in "$₹€£%"):
            s += 1.0
        s += min(2.0, max(0, len(t) - 4) * 0.25)
        if t not in COMMON:
            s += 0.8
        prev = words[i - 1]["text"].strip() if i else "."
        if raw[:1].isupper() and prev[-1:] not in ".?!" and i > 0:
            s += 1.2
        if raw.rstrip()[-1:] in "!":
            s += 0.8
        if counts.get(t, 0) > 1:
            s += 0.3 * min(3, counts[t] - 1)
        if emphasis is not None:
            s += max(-1.0, min(2.5, emphasis[i] * 0.35))
        scores.append(s)
    return scores


def pick_keywords(words: list[dict], emphasis: list[float] | None = None, ratio: float = 0.14,
                  min_gap: int = 3) -> list[int]:
    if not words:
        return []
    scores = score_words(words, emphasis)
    k = max(1, int(round(len(words) * ratio)))
    order = sorted(range(len(words)), key=lambda i: -scores[i])
    chosen: list[int] = []
    for i in order:
        if scores[i] < 2.0 or len(chosen) >= k:
            break
        if all(abs(i - j) >= min_gap for j in chosen):
            chosen.append(i)
    return sorted(chosen)


def headline_phrases(words: list[dict], picks: list[int], every: float = 4.5) -> list[dict]:
    """Short phrases (1–2 words) to float above the speaker, spaced at least `every` seconds."""
    out = []
    last = -1e9
    for i in picks:
        w = words[i]
        if w["start"] - last < every:
            continue
        text = _clean(w["text"]).upper() if not re.search(r"[ఀ-౿]", w["text"]) else w["text"].strip()
        if not text:
            continue
        # pair with the next meaningful word when it is close (e.g. "3 TIPS")
        if i + 1 < len(words):
            n = _clean(words[i + 1]["text"])
            if n and n not in STOP_EN and words[i + 1]["start"] - w["end"] < 0.25 and len(text) + len(n) < 16:
                text = f"{text} {n.upper()}"
        out.append({"text": text, "start": w["start"], "wordIndex": i})
        last = w["start"]
    return out
