"""Auto Reel: one step from a video (plus an optional separate voice recording, script and instruction)
to a captioned Reel with animations chosen from what is said.

The animation choice is rule-based and explainable (no hidden model): the timed caption words are
scanned for steps ("first … second …"), numbers ("10K", "50 percent", "3x"), warnings ("don't",
"mistake"), calls to action ("follow", "comment") and the highlighted keywords, and each finding is
mapped to the FX-library effect that shows it best. Effects never overlap and keep a minimum gap
that depends on the chosen amount.
"""
from __future__ import annotations

import re
import time

from .. import ffutil, storage
from ..captions import script as sc
from ..render.timeline import map_words, total_duration
from ..schema import make_clip, make_item, uid
from .ops import (Ctx, add_captions, add_transitions, audio_preset, auto_enhance, normalize_audio, op,
                  remove_silences, set_aspect, set_caption_style, zoom_on_keywords)

AMOUNTS = {"none": None, "few": 12.0, "some": 7.0, "lots": 4.0}   # minimum seconds between effects
ORDINALS = {"first": 1, "firstly": 1, "second": 2, "secondly": 2, "third": 3, "thirdly": 3, "fourth": 4,
            "fifth": 5, "next": 0, "finally": 9, "lastly": 9, "last": 9}
WARN = {"don't": "DON'T", "dont": "DON'T", "never": "NEVER", "stop": "STOP", "mistake": "MISTAKE",
        "mistakes": "MISTAKES", "wrong": "WRONG", "avoid": "AVOID", "worst": "WORST"}
FILLER = {"the", "a", "an", "to", "of", "and", "or", "is", "are", "your", "you", "my", "in", "on", "for", "it",
          "that", "this", "with", "be", "do", "so", "then", "step", "tip", "one", "two", "three", "is,"}
NUM_WORDS = {"percent": "%", "percentage": "%", "thousand": "K", "k": "K", "million": "M", "times": "X"}


def _n(t: str) -> str:
    return re.sub(r"[^\w'%.]+", "", (t or "").lower()).strip(".")


def _wait_ready(ctx: Ctx, aid: str, timeout: float = 1800) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        a = storage.load_assets(ctx.pid).get(aid)
        if not a:
            raise ValueError("That file is not in this project.")
        if a.get("status") == "ready":
            return a
        if a.get("status") == "error":
            raise ValueError(f"{a.get('name')}: {a.get('error') or 'import failed'}")
        ctx.progress(0.0, f"Waiting for {a.get('name')} to finish importing")
        time.sleep(1.0)
    raise ValueError("Import is taking too long; try again when the file shows as ready.")


def mux_voiceover(ctx: Ctx, video: dict, audio: dict) -> dict:
    """Your video with a separately recorded voice: picture from the video (looped if shorter), sound from the audio."""
    from ..media.ingest import ingest
    aid = uid("m_")
    d = storage.media_dir(ctx.pid, aid)
    out = d / "source.mp4"
    base = ["-stream_loop", "-1", "-i", video["path"], "-i", audio["path"], "-map", "0:v:0", "-map", "1:a:0"]
    try:
        ffutil.run(base + ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)])
    except Exception:
        ffutil.run(base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)])
    name = f"{video.get('name', 'video')} + {audio.get('name', 'voice')}"
    storage.update_asset(ctx.pid, aid, id=aid, name=name, path=str(out), status="queued", ready=False, added=time.time(),
                         voiceover={"video": video["id"], "audio": audio["id"]})

    class _J:  # ingest reports progress through ctx
        def update(self, f, msg=None):
            ctx.progress(0.02 + 0.06 * f, msg)
    return ingest(_J(), ctx.pid, aid, str(out))


def concat_videos(ctx: Ctx, vs: list[dict]) -> dict:
    """Several clips joined in order (picture only, at the first clip's size), for laying one voice over them."""
    from ..media.ingest import ingest
    aid = uid("m_")
    d = storage.media_dir(ctx.pid, aid)
    out = d / "source.mp4"
    w = int(vs[0].get("width") or 1080) // 2 * 2
    h = int(vs[0].get("height") or 1920) // 2 * 2
    args, chains = [], []
    for k, v in enumerate(vs):
        args += ["-i", v["path"]]
        chains.append(f"[{k}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                      f"setsar=1,fps=30,format=yuv420p[v{k}]")
    graph = ";".join(chains) + ";" + "".join(f"[v{k}]" for k in range(len(vs))) + f"concat=n={len(vs)}:v=1:a=0[v]"
    ffutil.run(args + ["-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", str(out)])
    storage.update_asset(ctx.pid, aid, id=aid, name=" + ".join(v.get("name", "clip") for v in vs), path=str(out),
                         status="queued", ready=False, added=time.time())

    class _J:
        def update(self, f, msg=None):
            ctx.progress(0.03, msg)
    return ingest(_J(), ctx.pid, aid, str(out))


# ---------------------------------------------------------------- choosing animations

def _phrase_after(words: list[dict], i: int, n: int = 5) -> str:
    out = []
    for w in words[i + 1:i + 8]:
        t = _n(w["text"])
        if not t or t in ORDINALS:
            break
        if t in FILLER and not out:
            continue
        out.append(w["text"].strip(",.!?;:"))
        if len(out) >= n or re.search(r"[.!?]$", w["text"]):
            break
    while len(out) > 1 and _n(out[-1]) in FILLER | {"every", "on", "at", "by"}:
        out.pop()
    return " ".join(out).strip().capitalize()


def _number_at(words: list[dict], i: int) -> str | None:
    """'10K', '50%', '3X' from a token and the word after it ('50 percent', '10 thousand', '3 times')."""
    t = words[i]["text"].strip(",.!?;:").replace(",", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kKmM%xX]?)", t)
    if not m:
        return None
    num, suf = m.group(1), m.group(2).upper()
    if not suf and i + 1 < len(words):
        suf = NUM_WORDS.get(_n(words[i + 1]["text"]), "")
    if not suf and float(num) < 10:
        return None
    return num + suf


OBJECTIVE_NAMES = {"awareness": "Awareness", "traffic": "Traffic", "engagement": "Engagement", "leads": "Leads",
                   "lead": "Leads", "sales": "Sales", "conversions": "Sales"}
JOIN_KINDS = {"inner": "inner", "left": "left", "right": "right", "full": "full", "outer": "full"}
METRIC_WORDS = {"cpm": "cpm", "cpc": "cpc", "cpl": "cpl", "cvr": "cvr"}


def topic_candidates(words: list[dict], total: float, kinds: set[str] | None = None) -> list[tuple]:
    """SQL and marketing explainer cards for the topics you talk about (English terms, also inside Telugu speech)."""
    lw = [_n(w["text"]) for w in words]
    out: list[tuple] = []
    seen: set[str] = set()

    def add(key, i, dur, args, score=12.0):
        if key in seen or (kinds is not None and args["fx"] not in kinds):
            return
        seen.add(key)
        out.append((score, words[i]["start"] - 0.3, min(dur, max(1.5, total - words[i]["start"])), args))

    text = " ".join(lw)
    for i, t in enumerate(lw):
        nxt = " ".join(lw[i:i + 4])
        if t in ("join", "joins", "joined") or t.endswith("join"):
            prev = lw[i - 1] if i else ""
            kind = JOIN_KINDS.get(prev, JOIN_KINDS.get(lw[i - 2] if i > 1 else "", "inner"))
            add(f"join-{kind}", max(0, i - 1), 7.0, {"fx": "sql-join", "opts": {"type": kind}})
        if t in ("campaign", "campaigns") and ("ad set" in text or "adset" in text or "ad sets" in text or "three levels" in text
                                               or any(x in ("set", "sets") for x in lw[i + 1:i + 6])):
            add("structure", i, 6.0, {"fx": "ads-structure"})
        if t in ("objective", "objectives", "goal") or (t in OBJECTIVE_NAMES and "objective" in text):
            sel = next((OBJECTIVE_NAMES[x] for x in lw[i:i + 14] if x in OBJECTIVE_NAMES), None) or \
                next((OBJECTIVE_NAMES[x] for x in lw if x in OBJECTIVE_NAMES), "Leads")
            add("objective", i, 5.5, {"fx": "ads-objective", "opts": {"selected": sel}})
        if t in ("location", "locations", "radius", "hyderabad", "telangana") or (t == "targeting" and "location" in nxt):
            near = lw[max(0, i - 15):i + 25]
            level = "city" if ("hyderabad" in near or "radius" in near or "km" in near or "city" in near) else \
                "state" if ("telangana" in near or "state" in near) else "country"
            km = next((re.sub(r"\D", "", lw[j]) for j in range(max(0, i - 15), min(len(lw), i + 25))
                       if re.fullmatch(r"\d+", lw[j]) and j + 1 < len(lw) and lw[j + 1] in ("km", "kilometers", "kilometres", "kms")), None)
            opts = {"level": level, **({"radius": km} if km else {})}
            add("location", i, 6.5, {"fx": "ads-location", "opts": opts})
        if t == "ctr" or nxt.startswith(("click through", "clickthrough", "click-through")):
            add("ctr", i, 5.5, {"fx": "ctr-funnel"})
        if t == "roas" or (t == "return" and i + 1 < len(lw) and lw[i + 1] == "on" and "spend" in lw[i + 2:i + 5]):
            add("roas", i, 5.5, {"fx": "roas"})
        if t in METRIC_WORDS:
            add(f"metric-{t}", i, 4.5, {"fx": "metric-card", "opts": {"metric": METRIC_WORDS[t]}}, 11.0)
        if nxt.startswith("conversion rate"):
            add("metric-cvr", i, 4.5, {"fx": "metric-card", "opts": {"metric": "cvr"}}, 11.0)
        if t == "funnel":
            add("funnel", i, 5.5, {"fx": "ads-funnel"})
        # reel animation library motion graphics
        if t == "where" and ("sql" in text or "query" in text or "filter" in text or "table" in text):
            add("where", i, 5.0, {"fx": "table-highlight", "opts": {"rows": "1,3", "title": "WHERE keeps only matching rows"}}, 11.5)
        if t in ("query", "code", "select") and "sql" in text and "code" not in seen:
            seen.add("code")
            out.append((10.5, words[i]["start"] - 0.2, 5.0, {"fx": "code-reveal"}))
        if t in ("steps", "process", "workflow", "pipeline"):
            add("flow", i, 5.5, {"fx": "flowchart"}, 10.5)
        if t in ("click", "tap", "press") and lw[i + 1:i + 3] and any(x in ("button", "publish", "the", "on") for x in lw[i + 1:i + 3]):
            btn = next((words[j]["text"].strip(",.!?").capitalize() for j in range(i + 1, min(len(lw), i + 5))
                        if lw[j] not in FILLER and lw[j] not in ("button", "on")), "Publish")
            add("click", i, 3.5, {"fx": "cursor-click", "text": btn}, 10.5)
        if t.endswith("%") or (t in ("percent", "percentage") and i and re.fullmatch(r"\d+(\.\d+)?", lw[i - 1])):
            val = re.sub(r"[^\d.]", "", t if t.endswith("%") else lw[i - 1])
            if val:
                add(f"donut-{val}", max(0, i - (0 if t.endswith('%') else 1)), 4.0, {"fx": "donut", "opts": {"value": val}}, 10.0)
    return out


def plan_animations(words: list[dict], total: float, amount: str = "some", topic_words: list[dict] | None = None,
                    kinds: set[str] | None = None) -> list[dict]:
    """add_fx arguments for the effects that suit what is said, in timeline seconds. Each pick carries
    `alts`: other animations that fit the same moment ("Try another animation")."""
    gap = AMOUNTS.get(amount, AMOUNTS["some"])
    if gap is None or not words or total < 3:
        return []
    cands: list[tuple[float, float, float, dict]] = topic_candidates(topic_words or words, total, kinds)
    lw = [_n(w["text"]) for w in words]
    end_zone = total * 0.6

    # steps: "first … second … third" → a checklist that ticks as each step is said
    steps = [i for i, t in enumerate(lw) if t in ORDINALS and ORDINALS[t] != 0]
    if len(steps) >= 2:
        items = [(_phrase_after(words, i) or f"Step {k + 1}") for k, i in enumerate(steps[:5])]
        s0 = max(0.0, words[steps[0]]["start"] - 0.3)
        ticks = [words[i]["end"] + 0.3 for i in steps[:5]]
        dur = min(total - s0, ticks[-1] - s0 + 2.0)
        cands.append((10.0, s0, dur, {"fx": "todo", "text": "|".join(items), "opts": {"ticks": "|".join(f"{t:.2f}" for t in ticks)}}))

    for i, t in enumerate(lw):
        w = words[i]
        # numbers → a glass card whose number counts up (or a "2X" box for multipliers)
        num = _number_at(words, i)
        if num:
            label = " ".join(x["text"].strip(",.!?") for x in words[i + 1:i + 3]
                             if _n(x["text"]) not in FILLER and _n(x["text"]) not in NUM_WORDS) or "Growth"
            if num.endswith("X"):
                cands.append((7.0, w["start"] - 0.2, 2.5, {"fx": "select-resize", "text": num}))
            else:
                cands.append((8.0, w["start"] - 0.3, 3.2, {"fx": "liquid-glass-graph", "text": label[:18], "opts": {"to": num}}))
        # warnings → a red stamp
        if t in WARN:
            cands.append((6.0, w["start"] - 0.1, 1.8, {"fx": "reject-stamp", "text": WARN[t]}))
        # calls to action near the end
        if w["start"] > end_zone and t in ("follow", "subscribe"):
            cands.append((7.5, w["start"] - 0.6, 2.4, {"fx": "tap", "opts": {"at": round(w["start"] + 0.3, 2)}}))
        if w["start"] > end_zone and t in ("comment", "comments"):
            nxt = next((x["text"].strip(",.!?\"'").upper() for x in words[i + 1:i + 4]
                        if _n(x["text"]) not in FILLER and _n(x["text"]) not in ("below", "down")), "")
            cands.append((7.0, w["start"] - 0.2, 3.0, {"fx": "comment-box", "text": nxt[:14] or "YES"}))

    # the keywords you stress → a big word behind you / a glowing word / a quick punch-in
    hls = [w for w in words if w.get("hl") and len(_n(w["text"])) >= 4 and _n(w["text"]) not in FILLER]
    looks = ["backdrop-word", "spotlight", "lean-in"]
    for k, w in enumerate(hls):
        fx = looks[k % len(looks)]
        args = {"fx": fx} if fx == "lean-in" else {"fx": fx, "text": w["text"].strip(",.!?;:").upper()[:12]}
        score = 5.0 if w["start"] < 4 else 3.0   # the hook gets one first
        cands.append((score, w["start"] - 0.15, 2.4 if fx != "lean-in" else 1.6, args))

    if kinds is not None:
        cands = [c for c in cands if c[3]["fx"] in kinds]
    # greedy: best first, no overlap, at least `gap` seconds apart, inside the video
    chosen: list[tuple[float, float, dict]] = []
    topic_ix: set[int] = set()
    for score, s, d, args in sorted(cands, key=lambda c: (-c[0], c[1])):
        s = max(0.3, s)
        d = min(d, total - s - 0.3)
        if d < 1.0:
            continue
        if score >= 11:
            # explainer cards hand over to each other: an earlier card ends just before this one starts
            clash = [k for k, (a, dd, _) in enumerate(chosen) if s < a + dd and a < s + d]
            if all(k in topic_ix and s - chosen[k][0] >= 3.0 for k in clash):
                for k in clash:
                    a, dd, x = chosen[k]
                    chosen[k] = (a, round(s - 0.2 - a, 2), x)
                topic_ix.add(len(chosen))
                chosen.append((s, d, args))
                continue
        if any(s < e + max(0.4, gap * 0.3) and s + d + max(0.4, gap * 0.3) > a for a, e, _ in
               [(a, a + dd, x) for a, dd, x in chosen]):
            continue
        if any(abs(s - a) < gap for a, _, _ in chosen):
            continue
        chosen.append((s, d, args))
    out = []
    word = next((w["text"].strip(",.!?;:").upper()[:12] for w in words if w.get("hl")), "")
    for s, d, args in sorted(chosen, key=lambda c: c[0]):
        near = [c[3] for c in cands if c[3] is not args and abs(c[1] - s) < 3.0 and c[3]["fx"] != args["fx"]]
        kw = next((w["text"].strip(",.!?;:").upper()[:12] for w in words if w.get("hl") and abs(w["start"] - s) < 4), word)
        generic = [{"fx": "backdrop-word", "text": kw}, {"fx": "spotlight", "text": kw}, {"fx": "lean-in"}] if kw else [{"fx": "lean-in"}]
        alts, names = [], {args["fx"]}
        for a in near + generic:
            if a["fx"] not in names:
                names.add(a["fx"])
                alts.append({k: v for k, v in a.items() if k in ("fx", "text", "opts")})
        out.append({**args, "start": round(s, 2), "duration": round(d, 2), "alts": alts[:4]})
    return out


# ---------------------------------------------------------------- the op

# Ready-made editing styles: caption look, how many animations, zooms, music mood and level.
# Educational styles keep zooms off (the face stays steady) and add explainer cards for the topic.
STYLES = {
    "educational": {"label": "Professional educational reel", "caption": "clean-box", "amount": "some", "zooms": False, "music": "calm", "volume": 0.12},
    "sql": {"label": "SQL tutorial", "caption": "sqlreel", "amount": "some", "zooms": False, "music": "calm", "volume": 0.1,
            "kinds": {"sql-join", "todo", "backdrop-word", "spotlight", "liquid-glass-graph", "reject-stamp", "tap", "comment-box", "select-resize"}},
    "marketing": {"label": "Digital marketing explainer", "caption": "pill", "amount": "some", "zooms": False, "music": "upbeat", "volume": 0.12},
    "meta-ads": {"label": "Meta Ads tutorial", "caption": "clean-box", "amount": "some", "zooms": False, "music": "corporate", "volume": 0.11},
    "personal": {"label": "Personal branding", "caption": "elegant", "amount": "few", "zooms": False, "music": "warm", "volume": 0.14},
    "business": {"label": "Business promotional reel", "caption": "hype", "amount": "lots", "zooms": True, "music": "upbeat", "volume": 0.18},
    "story": {"label": "Instagram storytelling reel", "caption": "minimal", "amount": "few", "zooms": False, "music": "cinematic", "volume": 0.14},
    "dashboard": {"label": "Dashboard walkthrough", "caption": "subtitle", "amount": "few", "zooms": False, "music": "corporate", "volume": 0.1},
    "podcast": {"label": "Podcast-style video", "caption": "subtitle", "amount": "none", "zooms": False, "music": None, "volume": 0.0, "sfx": False},
    "ai-explainer": {"label": "AI-generated explainer video", "caption": "neon", "amount": "some", "zooms": True, "music": "upbeat", "volume": 0.13},
}
FORMATS = {"9:16": "9:16", "reel": "9:16", "shorts": "9:16", "16:9": "16:9", "youtube": "16:9", "1:1": "1:1", "4:5": "4:5"}


def add_music(ctx: Ctx, p: dict, mood: str, volume: float) -> dict:
    """Original background music (audio/music.py) for the whole Reel, ducked under the voice."""
    from ..audio.music import make_bed
    from ..media.ingest import ingest
    total = total_duration(p)
    aid = uid("m_")
    d = storage.media_dir(ctx.pid, aid)
    path = d / "source.wav"
    make_bed(str(path), total + 0.5, mood)
    storage.update_asset(ctx.pid, aid, id=aid, name=f"Music ({mood}).wav", path=str(path), status="queued", ready=False,
                         added=time.time(), generated="music")

    class _J:
        def update(self, f, msg=None):
            ctx.progress(0.5, msg)
    a = ingest(_J(), ctx.pid, aid, str(path))
    from ..schema import DEFAULT_AUDIO_CLIP, _merge_item
    clip = _merge_item(DEFAULT_AUDIO_CLIP, {"assetId": a["id"], "in": 0.0, "out": float(a.get("duration") or total), "start": 0.0,
                                           "volume": float(volume), "duck": True, "role": "music", "fadeIn": 1.0,
                                           "fadeOut": 1.5}, "a_")
    clip["auto"] = "auto_reel"
    p["tracks"]["audio"]["clips"] = [c for c in p["tracks"]["audio"]["clips"] if c.get("auto") != "auto_reel"] + [clip]
    p["audio"]["duckAmount"] = 0.7
    p["assets"] = storage.load_assets(ctx.pid)
    ctx.log.append(f"Background music: original {mood} track at {round(volume * 100)}%, lowered under your voice")
    return p


# ---------------------------------------------------------------- one box: work out everything from the text

STYLE_WORDS = [  # first match wins
    ("podcast", ("podcast", "interview style", "conversation")),
    ("sql", ("sql", "query", "queries", "join", "group by", "database", "mysql", "select ", "cte", "window function")),
    ("meta-ads", ("meta ads", "facebook ads", "instagram ads", "ads manager", "ad set", "campaign", "roas", "ctr", "cpc", "cpm")),
    ("dashboard", ("dashboard", "power bi", "tableau", "report walkthrough")),
    ("marketing", ("marketing", "seo", "brand awareness", "social media", "content strategy", "instagram", "followers", "reels")),
    ("business", ("promo", "promotional", "business", "product launch", "offer", "sale ")),
    ("personal", ("personal brand", "about me", "my journey", "introduce myself")),
    ("story", ("story", "storytelling", "vlog", "day in my life")),
    ("ai-explainer", ("ai tool", "chatgpt", "claude", "gemini", "prompt", "artificial intelligence")),
]
TELUGU = re.compile(r"[\u0C00-\u0C7F]")


SCRIPT_MARK = re.compile(r"^\s*(script|captions?|lyrics|text|స్క్రిప్ట్)\s*[:：]\s*(.*)$", re.I)
INSTR_MARK = re.compile(r"^\s*(instructions?|prompt|style|note)\s*[:：]\s*(.*)$", re.I)
INSTR_START = re.compile(r"\s*(please\s+)?(make|create|edit|add|give|turn|convert|cut|remove|use|i want|i need|can you)\b", re.I)


def split_text(text: str) -> tuple[str, str]:
    """(instructions, script) from the one box. A line "Script:" (or "---") starts the script; lines marked
    "Instructions:" are instructions; otherwise leading instruction-like lines before 3+ script lines are split off."""
    lines = (text or "").splitlines()
    for i, ln in enumerate(lines):
        m = SCRIPT_MARK.match(ln)
        if m or ln.strip() in ("---", "___", "***"):
            before = "\n".join(lines[:i]).strip()
            after = "\n".join(([m.group(2)] if m and m.group(2).strip() else []) + lines[i + 1:]).strip()
            before = "\n".join((INSTR_MARK.match(x).group(2) if INSTR_MARK.match(x) else x) for x in before.splitlines())
            return before.strip(), after
    instr, rest = [], []
    for ln in lines:
        m = INSTR_MARK.match(ln)
        (instr if m else rest).append(m.group(2) if m else ln)
    if instr:
        return "\n".join(instr).strip(), "\n".join(rest).strip()
    body = [x for x in lines if x.strip()]
    if len(body) >= 4 and INSTR_START.match(body[0]) and not TELUGU.search(body[0]):
        return body[0].strip(), "\n".join(body[1:]).strip()
    return "", (text or "").strip()


def infer_settings(text: str) -> dict:
    """Style, language, format and whether the text is a script, from whatever was typed."""
    t = " " + (text or "").lower() + " "
    style = next((k for k, keys in STYLE_WORDS if any(x in t for x in keys)), "educational")
    language = "te" if (TELUGU.search(text or "") or " telugu" in t) else "en" if " english" in t else "auto"
    fmt = ("16:9" if re.search(r"youtube(?! short)|landscape|16[:x]9|horizontal", t) else
           "1:1" if re.search(r"\bsquare\b|1[:x]1", t) else "4:5" if re.search(r"4[:x]5|portrait post", t) else "9:16")
    lines = [x for x in (text or "").splitlines() if x.strip()]
    n = len(re.findall(r"\S+", text or ""))
    instruction = re.match(r"\s*(please\s+)?(make|create|edit|add|give|turn|convert|cut|remove|use|i want|i need|can you)\b",
                           (text or "").lower())
    sentences = len(re.findall(r"[.!?।](\s|$)", text or ""))
    is_script = bool(TELUGU.search(text or "")) or ((len(lines) >= 3 or n >= 30 or sentences >= 3)
                                                    and not (instruction and len(lines) < 3))
    instr, scr = split_text(text)
    has_split = bool(instr) and bool(scr)
    return {"edit_style": style, "language": language, "format": fmt, "is_script": is_script or has_split,
            "label": STYLES[style]["label"], "instructions": instr if has_split else ("" if is_script else (text or "").strip()),
            "script_lines": len([x for x in (scr if (has_split or is_script) else "").splitlines() if x.strip()])}


def _script_lines(text: str) -> list[str]:
    lines = [re.sub(r"^\s*\[(card|challenge|outro)\]\s*", "", x).strip() for x in (text or "").splitlines()]
    lines = [x for x in lines if x]
    if len(lines) == 1:   # one paragraph: one line per sentence
        lines = [x.strip() for x in re.split(r"(?<=[.!?।])\s+", lines[0]) if x.strip()]
    return lines


def text_video(ctx: Ctx, p: dict, text: str, fmt: str = "9:16") -> dict:
    """No footage: a moving colour background, your text as big animated captions line by line, timed for reading."""
    from ..media.ingest import ingest
    lines = _script_lines(text)
    if not lines:
        raise ValueError("Paste the text you want in the video, or attach a video.")
    durs = [max(1.8, len(ln.split()) / 2.6 + 0.6) for ln in lines]
    total = sum(durs) + 1.0
    W, H = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}.get(fmt, (1080, 1920))
    aid = uid("m_")
    d = storage.media_dir(ctx.pid, aid)
    out = d / "source.mp4"
    ctx.progress(0.1, "Making the background")
    ffutil.run(["-f", "lavfi", "-i", f"gradients=s={W}x{H}:c0=0x1b1446:c1=0x3b1d6e:c2=0x0f3b5f:c3=0x5a1f4f:n=4:speed=0.012:r=30:d={total:.2f}",
                "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={total:.2f}", "-shortest",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)])
    storage.update_asset(ctx.pid, aid, id=aid, name="Text video background.mp4", path=str(out), status="queued", ready=False,
                         added=time.time(), generated="text-video")

    class _J:
        def update(self, f, msg=None):
            ctx.progress(0.2, msg)
    v = ingest(_J(), ctx.pid, aid, str(out))
    p["tracks"]["main"]["clips"] = [make_clip(v)]
    p["assets"] = storage.load_assets(ctx.pid)
    words, t = [], 0.5
    for ln, dur in zip(lines, durs):
        toks = ln.split()
        step = (dur - 0.3) / max(1, len(toks))
        for k, tok in enumerate(toks):
            words.append({"id": uid("w_"), "assetId": v["id"], "start": round(t + k * step, 3),
                          "end": round(t + (k + 1) * step - 0.02, 3), "text": tok, "conf": 1.0, "hl": False})
        t += dur
    p["captions"]["words"] = words
    p["captions"]["enabled"] = True
    p["captions"]["language"] = "te" if TELUGU.search(text) else "en"
    p.setdefault("script", {})["text"] = "\n".join(lines)
    ctx.log.append(f"Text video: {len(lines)} line(s), {total:.0f} s on a moving background (no footage given)")
    return p


AI_EVERY = {"none": None, "few": 20.0, "some": 12.0, "lots": 8.0}   # seconds between online pictures


def add_ai_visuals(ctx: Ctx, p: dict, words: list[dict], edit_style: str, amount: str, full: bool = False,
                   limit: int = 10, look: str | None = None) -> dict:
    """Online pictures for the important sentences (ai/visuals.py), as animated cards that avoid the other
    animations, or full screen behind each line of a text video. Offline or failing: logged, edit continues."""
    from ..ai import visuals as av
    prov = av.provider()
    if prov == "off" or not words:
        return p
    aspect = p["settings"].get("aspect") or "9:16"
    sents = av.sentences(words, min_words=3 if full else 5)
    if not full:
        every = AI_EVERY.get(amount, 12.0)
        if every is None:
            return p
        busy = [(x["start"] - 0.5, x["start"] + x["duration"] + 0.5) for x in p["tracks"]["fx"]["items"]]
        picked, last = [], -1e9
        for sn in sorted(sents, key=lambda x: -sum(1 for w in words if w.get("hl") and sn["start"] <= w["start"] <= sn["end"])):
            if any(a < sn["end"] and sn["start"] < b for a, b in busy) or any(abs(sn["start"] - q["start"]) < every for q in picked):
                continue
            picked.append(sn)
        sents = sorted(picked, key=lambda x: x["start"])
    if prov == "pollinations":   # free tier is slow: fewer, well-spread pictures
        limit = min(limit, av.FREE_LIMIT)
        if len(sents) > limit:
            step = len(sents) / limit
            sents = [sents[int(i * step)] for i in range(limit)]
    sents = sents[:limit]
    if not sents:
        return p
    p["tracks"]["fx"]["items"] = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") != "auto_reel_ai"]
    made, reason = [], None
    total = total_duration(p)
    for k, sn in enumerate(sents):
        ctx.progress(k / len(sents), f"Creating picture {k + 1} of {len(sents)} online ({prov}"
                     + (", free: about 45 s each)" if prov == "pollinations" else ")"))
        try:
            src = av.generate(av.scene_prompt(sn["text"], edit_style, look), aspect)
        except Exception as e:
            reason = str(e)[:200]
            if k == 0 or "HTTP 4" in reason or "urlopen" in reason or "Errno" in reason:
                break          # offline, no key or refused: do not wait on every sentence
            continue
        aid = uid("m_")
        d = storage.media_dir(ctx.pid, aid)
        dst = d / "source.png"
        dst.write_bytes(src.read_bytes())
        storage.update_asset(ctx.pid, aid, id=aid, name=f"AI picture {k + 1}.png", path=str(dst), status="queued", ready=False,
                             added=time.time(), generated="ai-image", prompt=sn["text"][:200])
        from ..media.ingest import ingest

        class _J:
            def update(self, f, msg=None):
                pass
        ingest(_J(), ctx.pid, aid, str(dst))
        s0 = max(0.0, sn["start"] - 0.2)
        dur = min(total - s0, max(2.0, sn["end"] - sn["start"] + 0.6) if full else min(4.0, max(2.5, sn["end"] - sn["start"] + 0.5)))
        opts = {"image": str(dst), "motion": "spin" if look == "3d-object" else ["zoom-in", "pan-left", "zoom-out", "pan-right"][k % 4]}
        if look == "stop-motion":
            opts["stop_motion"] = "8"
        if full:
            opts.update(full="1", dim="0.35")
        item = make_item("fx", fx="ai-image", start=round(s0, 2), duration=round(dur, 2), text="", opts=opts)
        item["auto"] = "auto_reel_ai"
        made.append(item)
    p["tracks"]["fx"]["items"] = made + p["tracks"]["fx"]["items"]   # pictures first: cards draw on top
    p["assets"] = storage.load_assets(ctx.pid)
    if made:
        ctx.log.append(f"Online AI pictures: {len(made)} ({av.status()['note']})")
    if reason:
        if "FREE_LIMIT" in reason or "HTTP 402" in reason or "HTTP 429" in reason:
            reason = ("the free picture service is busy (it allows about 1 picture per 45 seconds per network). "
                      "Press START again later, or add a GEMINI_API_KEY for faster, better pictures")
        ctx.log.append(f"Online pictures {'skipped' if not made else 'partly skipped'}: {reason}")
    return p


def add_ai_videos(ctx: Ctx, p: dict, words: list[dict], edit_style: str, full: bool = False, look: str | None = None) -> dict:
    """AI video clips (Veo / Sora, your key) for the most important sentences: picture-in-picture under your chin, or
    full screen behind the text in a text video. Capped (ai/videos.py MAX_CLIPS); failures logged, edit continues."""
    from ..ai import videos as avid
    from ..ai import visuals as av
    from ..media.ingest import ingest
    from ..schema import DEFAULT_OVERLAY_CLIP, _merge_item
    prov = avid.provider()
    if prov == "off":
        ctx.log.append("AI video clips: off. " + avid.status()["note"])
        return p
    sents = av.sentences(words, min_words=4)
    busy = [(x["start"] - 0.3, x["start"] + x["duration"] + 0.3) for x in p["tracks"]["fx"]["items"]
            if x.get("auto") != "auto_reel_ai" or not full]
    ranked = sorted(sents, key=lambda sn: -(sum(1 for w in words if w.get("hl") and sn["start"] <= w["start"] <= sn["end"])
                                             + (sn["end"] - sn["start"]) / 10))
    picked = []
    for sn in ranked:
        if len(picked) >= avid.MAX_CLIPS:
            break
        if not full and any(a < sn["end"] and sn["start"] < b for a, b in busy):
            continue
        if any(abs(sn["start"] - q["start"]) < 6 for q in picked):
            continue
        picked.append(sn)
    picked.sort(key=lambda x: x["start"])
    p["tracks"]["overlay"]["clips"] = [c for c in p["tracks"]["overlay"]["clips"] if c.get("auto") != "auto_reel_video"]
    aspect = p["settings"].get("aspect") or "9:16"
    made, reason = 0, None
    for k, sn in enumerate(picked):
        msg = f"Creating video clip {k + 1} of {len(picked)} with {prov} (a few minutes each)"
        ctx.progress(k / max(1, len(picked)), msg)
        try:
            src = avid.generate(avid.clip_prompt(sn["text"], edit_style, look), aspect,
                                progress=lambda f, k=k: ctx.progress((k + f) / max(1, len(picked)), msg))
        except Exception as e:
            reason = str(e)[:200]
            break
        aid = uid("m_")
        d = storage.media_dir(ctx.pid, aid)
        dst = d / "source.mp4"
        dst.write_bytes(src.read_bytes())
        storage.update_asset(ctx.pid, aid, id=aid, name=f"AI video {k + 1}.mp4", path=str(dst), status="queued", ready=False,
                             added=time.time(), generated="ai-video", prompt=sn["text"][:200])

        class _J:
            def update(self, f, msg=None):
                pass
        a = ingest(_J(), ctx.pid, aid, str(dst))
        dur = min(float(a.get("duration") or 4), max(2.5, sn["end"] - sn["start"] + 0.8))
        tr = ({"fit": "fill", "scale": 1.0, "x": 0.0, "y": 0.0} if full else
              {"fit": "custom", "scale": 0.62, "x": 0.0, "y": 0.2})
        c = _merge_item(DEFAULT_OVERLAY_CLIP, {"assetId": aid, "in": 0.0, "out": round(dur, 3),
                                               "start": round(max(0.0, sn["start"] - 0.2), 3), "muted": True}, "c_")
        c["transform"].update(tr)
        c["auto"] = "auto_reel_video"
        p["tracks"]["overlay"]["clips"].append(c)
        made += 1
    p["assets"] = storage.load_assets(ctx.pid)
    if made:
        ctx.log.append(f"AI video clips: {made} ({avid.status()['note']})")
    if reason:
        ctx.log.append(f"AI video clips {'skipped' if not made else 'partly skipped'}: {reason}")
    return p


def add_animation_sounds(ctx: Ctx, p: dict, fx: list[dict]) -> dict:
    """earshot sound effects in sync with the animations: a swoosh as a card slides in, a pop per checklist
    tick, a stamp, a tap, a coin… (audio/sfx_library.py). Replaces the ones a previous run added."""
    from ..audio import sfx_library as sl
    p["tracks"]["audio"]["clips"] = [c for c in p["tracks"]["audio"]["clips"] if c.get("auto") != "auto_reel_sfx"]
    n = 0
    for f in fx:
        name = sl.FX_SOUND.get(f["fx"])
        if not name:
            continue
        times = [f["start"] + 0.05]
        if f["fx"] == "todo" and (f.get("opts") or {}).get("ticks"):
            times += [float(x) for x in str(f["opts"]["ticks"]).split("|") if x]
        if f["fx"] == "tap" and (f.get("opts") or {}).get("at"):
            times = [float(f["opts"]["at"])]
        try:
            a = sl.ensure_asset(ctx.pid, name)
            tick = sl.ensure_asset(ctx.pid, "tick") if f["fx"] == "todo" else None
        except Exception as e:  # a missing sound never stops the edit
            ctx.log.append(f"Sound effect skipped: {e}")
            continue
        for k, t in enumerate(times):
            p["tracks"]["audio"]["clips"].append(sl.clip(tick if (tick and k) else a, t, auto="auto_reel_sfx"))
            n += 1
    if n:
        p["assets"] = storage.load_assets(ctx.pid)
        ctx.log.append(f"Sound effects: {n}, in sync with the animations (earshot)")
    return p


@op("auto_reel", "Auto Reel: video(s) (+ optional separate voice audio, script, instruction) → Reel with captions, natural "
    "enhance, Reel voice, music, and animations chosen from what you say (SQL and marketing explainer cards included).",
    {"video": "video asset id (default: the first clip on the timeline)", "videos": "several video asset ids, in order",
     "audio": "voice recording asset id (optional)", "script": "your script for exact captions (optional)",
     "prompt": "what you want, in plain words (optional)", "edit_style": f"one of {list(STYLES)}",
     "style": "caption style or 'auto'", "language": "auto, en or te", "amount": "animations: none, few, some, lots or 'auto'",
     "format": "9:16, 16:9, 1:1 or 4:5", "music": "auto, none, or a mood: calm, upbeat, corporate, cinematic, warm",
     "cut_pauses": "remove long pauses (default true)", "sfx": "sound effects on the animations (default: the style's)",
     "ai_visuals": "auto (online pictures when online) or off",
     "ai_video": "auto (AI video clips with your Veo / Sora key, paid per second) or off",
     "look": "picture look: auto, photo, whiteboard, paper-cut, 2d-character, 3d-object, isometric, stop-motion"})
def auto_reel(ctx: Ctx, p: dict, video: str | None = None, audio: str | None = None, script: str | None = None,
              prompt: str | None = None, style: str = "auto", language: str = "auto", amount: str = "auto",
              cut_pauses: bool = True, model: str | None = None, edit_style: str = "auto",
              videos: list | None = None, format: str = "auto", music: str = "auto", sfx: bool | None = None,
              ai_visuals: str = "auto", ai_video: str = "off", look: str = "auto") -> dict:
    from . import reel_ops
    from .planner import plan as plan_prompt
    from .ops import OPS
    p0, p1 = ctx.p0, ctx.p1
    span = lambda a, b: (p0 + (p1 - p0) * a, p0 + (p1 - p0) * b)  # noqa: E731
    text_all = "\n".join(x for x in (script, prompt) if x)
    guess = infer_settings(text_all)
    if look in (None, "", "auto"):
        lt = (text_all or "").lower()
        look = next((k for k, keys in (("whiteboard", ("whiteboard",)), ("paper-cut", ("paper cut", "paper-cut", "collage")),
                                       ("2d-character", ("cartoon", "2d character", "animated character")),
                                       ("isometric", ("isometric",)), ("stop-motion", ("stop motion", "stop-motion")),
                                       ("3d-object", ("3d object", "3d product", "product spin")), ("photo", ("realistic", "photo"))
                                       ) if any(x in lt for x in keys)), None)
    if script in (None, "") and prompt:
        instr, scr = split_text(prompt)
        if instr and scr:                       # "instructions … Script: …" in the one box
            prompt, script = instr, scr
        elif guess["is_script"]:                # the one box held a script, not an instruction
            script, prompt = prompt, None
    if edit_style in (None, "", "auto"):
        edit_style = guess["edit_style"]
    if format in (None, "", "auto"):
        format = guess["format"]
    if language in (None, "", "auto") and guess["language"] != "auto":
        language = guess["language"]
    sty = STYLES.get(edit_style) or STYLES["educational"]
    if amount in (None, "", "auto"):
        amount = sty["amount"]
    zooms = sty["zooms"]

    # 0. what the instruction asks for (amount / caption style words), planned up front
    planned = []
    if prompt and prompt.strip():
        t = prompt.lower()
        if re.search(r"\bno (animation|effect)s?\b|without (animation|effect)s?", t):
            amount = "none"
        elif re.search(r"\b(lots|many|more|maximum|energetic|hype|crazy)\b", t):
            amount = "lots"
        elif re.search(r"\b(minimal|simple|calm|clean|subtle|few)\b", t):
            amount = "few"
        if re.search(r"\bno (zoom|zooms)\b|without zoom", t):
            zooms = False
        if re.search(r"\bno music\b|without music", t):
            music = "none"
        from ..captions.ass import CAPTION_PRESETS
        named = next((k for k in sorted(CAPTION_PRESETS, key=len, reverse=True)
                      if re.search(rf"\b{re.escape(k.replace('-', ' '))}\b|\b{re.escape(k)}\b", t)), None)
        if named and style in (None, "", "auto"):
            style = named
        res = plan_prompt(prompt, p)
        planned = [o for o in res.get("ops", []) if o.get("op") not in ("professional_reel", "auto_reel", "add_captions")]
        ctx.log.append(f"Your instruction: {len(planned)} extra step(s)" + (f" ({res['warning']})" if res.get("warning") else ""))

    # 1. the footage (several clips in order) and the separate voice recording
    ctx.p0, ctx.p1 = span(0.0, 0.1)
    clips = p["tracks"]["main"]["clips"]
    ids = [x for x in (videos or []) if x] or [video or (clips[0]["assetId"] if clips else None)]
    if not ids[0]:
        vids = [a for a in storage.load_assets(ctx.pid).values() if a.get("kind") == "video" and not a.get("generated")]
        ids = [vids[0]["id"]] if vids else []
    if not ids and not audio:
        text = script or (prompt if guess["is_script"] else None)
        if not text:
            raise ValueError("Attach your video (or voice), or paste the script / text you want in the video.")
        return _finish_text_video(ctx, p, text, format, sty, edit_style, amount, music, sfx, span, p0, p1, ai_visuals,
                                  ai_video, look, style)
    if not ids:
        raise ValueError("Attach a video to go with the voice recording (or paste text for a text video).")
    vs = [_wait_ready(ctx, x) for x in ids]
    for v_ in vs:
        if v_.get("kind") != "video":
            raise ValueError(f"{v_.get('name')} is not a video.")
    v = vs[0]
    if audio:
        a = _wait_ready(ctx, audio)
        if not a.get("hasAudio"):
            raise ValueError(f"{a.get('name')} has no sound.")
        if len(vs) > 1:   # several clips + one voice: join the clips first, then lay the voice over them
            v = concat_videos(ctx, vs)
        v = mux_voiceover(ctx, v, a)
        ctx.log.append(f"Used {a.get('name')} as the voice of {', '.join(x.get('name', '') for x in vs)}")
        p["tracks"]["main"]["clips"] = [make_clip(v)]
    elif len(vs) > 1 or not clips or clips[0]["assetId"] != v["id"]:
        p["tracks"]["main"]["clips"] = [make_clip(x) for x in vs]
        if len(vs) > 1:
            ctx.log.append(f"Placed {len(vs)} clips in order")
    p["assets"] = storage.load_assets(ctx.pid)
    p["tracks"]["fx"]["items"] = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") != "auto_reel"]
    has_voice = any(x.get("hasAudio") for x in vs) or bool(audio)
    if not has_voice and not script:
        ctx.log.append("This video has no sound: no captions. Add your voice recording or a script.")

    # 2. format, pauses, voice, natural look
    steps = [(set_aspect, {"aspect": FORMATS.get(str(format), "9:16")})]
    if cut_pauses and has_voice:
        steps.append((remove_silences, {}))
    steps += [(audio_preset, {"preset": "reel"}), (auto_enhance, {"strength": 0.7})]
    for k, (fn, args) in enumerate(steps):
        ctx.p0, ctx.p1 = span(0.1 + 0.25 * k / len(steps), 0.1 + 0.25 * (k + 1) / len(steps))
        p = fn(ctx, p, **args)

    # 3. captions: your script (exact words, Telugu or English) or the speech itself, in its own script
    ctx.p0, ctx.p1 = span(0.35, 0.72)
    cap = style if style and style != "auto" else ("telugu-pop" if language == "te" else sty["caption"])
    if script and script.strip():
        p = reel_ops.script_captions(ctx, p, script=script, style=cap, model=model)
    elif has_voice:
        p = add_captions(ctx, p, language=language or "auto", style=cap, model=model)
        if style in (None, "", "auto") and p["captions"].get("language") == "te" and cap not in ("sqlreel",):
            p = set_caption_style(ctx, p, "telugu-pop")

    cw = p["captions"].get("words") or []
    if cw and sum(bool(re.search(r"\w", w["text"])) for w in cw) < len(cw) * 0.5:
        ctx.log.append("Warning: the speech model could not read this language well. Use a bigger model "
                       "(STUDIO_WHISPER_MODEL=medium or large-v3 for Telugu) or paste your script for exact subtitles.")

    # 4. animations that suit what is said (+ SQL / marketing explainer cards), smooth cuts
    ctx.p0, ctx.p1 = span(0.72, 0.8)
    words = map_words(p) if p["captions"].get("enabled") else []
    topic_words = words
    if words and p["captions"].get("language") not in (None, "en"):
        # Telugu speech: English terms (JOIN, CTR, campaign…) are found in the English-mode timing transcript
        try:
            reel_ops.ensure_timing(ctx, p, model)
            topic_words = words + reel_ops.timing_words(p)
            topic_words.sort(key=lambda w: w["start"])
        except Exception:
            topic_words = words
    total = total_duration(p)
    fx = plan_animations(words, total, amount, topic_words=topic_words, kinds=sty.get("kinds"))
    for f in fx:
        item = make_item("fx", fx=f["fx"], start=f["start"], duration=f["duration"], text=f.get("text", ""),
                         opts=f.get("opts") or {})
        item["auto"] = "auto_reel"
        item["alts"] = f.get("alts") or []
        p["tracks"]["fx"]["items"].append(item)
    if fx:
        ctx.log.append("Animations: " + ", ".join(f"{f['fx']} at {f['start']:.1f}s" for f in fx))
    elif amount != "none":
        ctx.log.append("No animations added (no speech found to place them on)")
    if sfx is None:
        sfx = sty.get("sfx", True)
    if prompt and re.search(r"\bno (sound effects|sfx)\b|without (sound effects|sfx)", prompt.lower()):
        sfx = False
    p = add_animation_sounds(ctx, p, fx if sfx else [])
    if prompt and re.search(r"\bno (ai|online) (pictures|images|visuals)\b|offline", prompt.lower()):
        ai_visuals = "off"
    if ai_visuals != "off" and edit_style != "podcast":
        ctx.p0, ctx.p1 = span(0.8, 0.84)
        p = add_ai_visuals(ctx, p, topic_words if p["captions"].get("language") not in (None, "en") else words, edit_style, amount,
                           look=look)
    if ai_video not in (None, "", "off") and edit_style != "podcast":
        ctx.p0, ctx.p1 = span(0.84, 0.86)
        p = add_ai_videos(ctx, p, topic_words if p["captions"].get("language") not in (None, "en") else words, edit_style, look=look)
    if words and zooms and amount in ("some", "lots"):
        p = zoom_on_keywords(ctx, p, every=9.0 if amount == "some" else 6.0)
    p = add_transitions(ctx, p, type="fade", jump_cuts=True)

    # 5. music: original bed in the style's mood (or none), always under the voice
    ctx.p0, ctx.p1 = span(0.8, 0.86)
    mood = sty["music"] if music in (None, "", "auto") else (None if music == "none" else music)
    if mood:
        p = add_music(ctx, p, mood, sty["volume"] or 0.12)
    p = normalize_audio(ctx, p, target=-14)

    # 6. anything else the instruction asked for
    for k, o in enumerate(planned):
        spec = OPS.get(o["op"])
        if not spec:
            continue
        ctx.p0, ctx.p1 = span(0.86 + 0.14 * k / len(planned), 0.86 + 0.14 * (k + 1) / len(planned))
        try:
            p = spec["fn"](ctx, p, **{kk: vv for kk, vv in (o.get("args") or {}).items() if vv is not None})
        except Exception as e:  # one step failing should not lose the Reel
            ctx.log.append(f"Skipped “{o['op']}”: {e}")
    ctx.p0, ctx.p1 = p0, p1
    p["settings"]["fps"] = 30
    p["autoReel"] = {"style": edit_style, "language": language, "format": format, "amount": amount}
    ctx.log.append(f"Style: {sty['label']}. Your Reel is ready: press Play to watch, Export to download.")
    return p


def _finish_text_video(ctx, p, text, format, sty, edit_style, amount, music, sfx, span, p0, p1, ai_visuals="auto",
                       ai_video="off", look=None, caption_style=None):
    ctx.p0, ctx.p1 = span(0.0, 0.4)
    p = set_aspect(ctx, p, aspect=FORMATS.get(str(format), "9:16"))
    p = text_video(ctx, p, text, FORMATS.get(str(format), "9:16"))
    cap = caption_style if caption_style not in (None, "", "auto") else (
        "telugu-pop" if p["captions"]["language"] == "te" else sty["caption"])
    p = set_caption_style(ctx, p, cap)
    st = p["captions"]["style"]   # the text is the content here: big, two lines, a short phrase at a time
    st.update(position=0.3, size=max(84, round(float(st.get("size") or 70) * 1.5)), maxWords=6, maxChars=22, lines=2)
    from .ops import highlight_keywords
    p = highlight_keywords(ctx, p)
    ctx.p0, ctx.p1 = span(0.4, 0.8)
    words = map_words(p)
    fx = plan_animations(words, total_duration(p), "some" if amount in ("none", None) else amount, kinds=sty.get("kinds"))
    fx = [f for f in fx if f["fx"] not in ("lean-in", "backdrop-word", "spotlight")] or fx   # no face to sit behind
    p["tracks"]["fx"]["items"] = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") != "auto_reel"]
    for f in fx:
        item = make_item("fx", fx=f["fx"], start=f["start"], duration=f["duration"], text=f.get("text", ""), opts=f.get("opts") or {})
        item["auto"], item["alts"] = "auto_reel", f.get("alts") or []
        p["tracks"]["fx"]["items"].append(item)
    if fx:
        ctx.log.append("Animations: " + ", ".join(f"{f['fx']} at {f['start']:.1f}s" for f in fx))
    p = add_animation_sounds(ctx, p, fx if (sfx if sfx is not None else sty.get("sfx", True)) else [])
    if ai_visuals != "off":
        ctx.p0, ctx.p1 = span(0.6, 0.85)
        p = add_ai_visuals(ctx, p, words, edit_style, amount, full=True, limit=12, look=look)
    if ai_video not in (None, "", "off"):
        p = add_ai_videos(ctx, p, words, edit_style, full=True, look=look)
        vids = [(c["start"], c["start"] + c["out"] - c["in"]) for c in p["tracks"]["overlay"]["clips"] if c.get("auto") == "auto_reel_video"]
        p["tracks"]["fx"]["items"] = [x for x in p["tracks"]["fx"]["items"] if not (
            x.get("auto") == "auto_reel_ai" and any(a < x["start"] + x["duration"] and x["start"] < b for a, b in vids))]
    ctx.p0, ctx.p1 = span(0.85, 1.0)
    mood = sty["music"] if music in (None, "", "auto") else (None if music == "none" else music)
    if music != "none":   # no voice to duck under: the music can sit higher
        p = add_music(ctx, p, mood or "calm", 0.32)
    p = normalize_audio(ctx, p, target=-14)
    ctx.p0, ctx.p1 = p0, p1
    p["settings"]["fps"] = 30
    p["autoReel"] = {"style": edit_style, "format": format, "amount": amount, "textVideo": True}
    ctx.log.append(f"Style: {sty['label']}. Your video is ready: press Play to watch, Export to download.")
    return p


@op("replan_animations", "Choose the animations again (keeps captions, cuts and sound).",
    {"amount": "none, few, some or lots", "edit_style": f"one of {list(STYLES)}", "start": "only from here (seconds)",
     "end": "only up to here (seconds)"})
def replan_animations(ctx: Ctx, p: dict, amount: str = "some", edit_style: str = "educational",
                      start: float | None = None, end: float | None = None) -> dict:
    from . import reel_ops
    sty = STYLES.get(edit_style) or STYLES["educational"]
    words = map_words(p) if p["captions"].get("enabled") else []
    if not words:
        raise ValueError("Add captions first: animations are placed on your words.")
    topic = words
    if p["captions"].get("language") not in (None, "en"):
        try:
            topic = sorted(words + reel_ops.timing_words(p), key=lambda w: w["start"])
        except Exception:
            pass
    lo, hi = float(start if start is not None else 0), float(end if end is not None else 1e9)
    keep = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") != "auto_reel" or not (lo <= x["start"] < hi)]
    total = total_duration(p)
    fx = [f for f in plan_animations(words, total, amount, topic_words=topic, kinds=sty.get("kinds"))
          if lo <= f["start"] < hi and not any(k["start"] < f["start"] + f["duration"] and f["start"] < k["start"] + k["duration"]
                                               for k in keep)]
    for f in fx:
        item = make_item("fx", fx=f["fx"], start=f["start"], duration=f["duration"], text=f.get("text", ""), opts=f.get("opts") or {})
        item["auto"], item["alts"] = "auto_reel", f.get("alts") or []
        keep.append(item)
    p["tracks"]["fx"]["items"] = keep
    if any(c.get("auto") == "auto_reel_sfx" for c in p["tracks"]["audio"]["clips"]):
        p = add_animation_sounds(ctx, p, [x for x in keep if x.get("auto") == "auto_reel"])
    ctx.log.append(f"Animations chosen again: {len(fx)}" + (": " + ", ".join(f["fx"] for f in fx) if fx else ""))
    return p
