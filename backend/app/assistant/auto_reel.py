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


def plan_animations(words: list[dict], total: float, amount: str = "some") -> list[dict]:
    """add_fx arguments for the effects that suit what is said, in timeline seconds."""
    gap = AMOUNTS.get(amount, AMOUNTS["some"])
    if gap is None or not words or total < 3:
        return []
    cands: list[tuple[float, float, float, dict]] = []   # (score, start, duration, add_fx args)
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

    # greedy: best first, no overlap, at least `gap` seconds apart, inside the video
    chosen: list[tuple[float, float, dict]] = []
    for score, s, d, args in sorted(cands, key=lambda c: (-c[0], c[1])):
        s = max(0.3, s)
        d = min(d, total - s - 0.3)
        if d < 1.0:
            continue
        if any(s < e + max(0.4, gap * 0.3) and s + d + max(0.4, gap * 0.3) > a for a, e, _ in
               [(a, a + dd, x) for a, dd, x in chosen]):
            continue
        if any(abs(s - a) < gap for a, _, _ in chosen):
            continue
        chosen.append((s, d, args))
    return [{**args, "start": round(s, 2), "duration": round(d, 2)} for s, d, args in sorted(chosen, key=lambda c: c[0])]


# ---------------------------------------------------------------- the op

@op("auto_reel", "Auto Reel: video (+ optional separate voice audio, script, instruction) → 9:16 Reel with "
    "captions, natural enhance, Reel voice, and animations chosen from what you say.",
    {"video": "video asset id (default: the first clip on the timeline)", "audio": "voice recording asset id (optional)",
     "script": "your script for exact captions (optional)", "prompt": "what you want, in plain words (optional)",
     "style": "caption style or 'auto'", "language": "auto, en or te", "amount": "animations: none, few, some, lots",
     "cut_pauses": "remove long pauses (default true)"})
def auto_reel(ctx: Ctx, p: dict, video: str | None = None, audio: str | None = None, script: str | None = None,
              prompt: str | None = None, style: str = "auto", language: str = "auto", amount: str = "some",
              cut_pauses: bool = True, model: str | None = None) -> dict:
    from . import reel_ops
    from .planner import plan as plan_prompt
    from .ops import OPS
    p0, p1 = ctx.p0, ctx.p1
    span = lambda a, b: (p0 + (p1 - p0) * a, p0 + (p1 - p0) * b)  # noqa: E731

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
        from ..captions.ass import CAPTION_PRESETS
        named = next((k for k in sorted(CAPTION_PRESETS, key=len, reverse=True)
                      if re.search(rf"\b{re.escape(k.replace('-', ' '))}\b|\b{re.escape(k)}\b", t)), None)
        if named and style in (None, "", "auto"):
            style = named
        res = plan_prompt(prompt, p)
        planned = [o for o in res.get("ops", []) if o.get("op") not in ("professional_reel", "auto_reel", "add_captions")]
        ctx.log.append(f"Your instruction: {len(planned)} extra step(s)" + (f" ({res['warning']})" if res.get("warning") else ""))

    # 1. the footage (and the separate voice recording)
    ctx.p0, ctx.p1 = span(0.0, 0.1)
    clips = p["tracks"]["main"]["clips"]
    vid_id = video or (clips[0]["assetId"] if clips else None)
    if not vid_id:
        vids = [a for a in storage.load_assets(ctx.pid).values() if a.get("kind") == "video"]
        vid_id = vids[0]["id"] if vids else None
    if not vid_id:
        raise ValueError("Add a video first (Media tab, or the video box in Auto Reel).")
    v = _wait_ready(ctx, vid_id)
    if v.get("kind") != "video":
        raise ValueError(f"{v.get('name')} is not a video.")
    if audio:
        a = _wait_ready(ctx, audio)
        if not a.get("hasAudio"):
            raise ValueError(f"{a.get('name')} has no sound.")
        v = mux_voiceover(ctx, v, a)
        ctx.log.append(f"Used {a.get('name')} as the voice of {storage.load_assets(ctx.pid)[vid_id].get('name')}")
    if not clips or clips[0]["assetId"] != v["id"] or audio:
        p["tracks"]["main"]["clips"] = [make_clip(v)]
    p["assets"] = storage.load_assets(ctx.pid)
    p["tracks"]["fx"]["items"] = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") != "auto_reel"]
    if not v.get("hasAudio") and not script:
        ctx.log.append("This video has no sound: no captions. Add your voice recording or a script.")

    # 2. format, pauses, voice, natural look
    steps = [(set_aspect, {"aspect": "9:16"})]
    if cut_pauses and v.get("hasAudio"):
        steps.append((remove_silences, {}))
    steps += [(audio_preset, {"preset": "reel"}), (auto_enhance, {"strength": 0.7})]
    for k, (fn, args) in enumerate(steps):
        ctx.p0, ctx.p1 = span(0.1 + 0.25 * k / len(steps), 0.1 + 0.25 * (k + 1) / len(steps))
        p = fn(ctx, p, **args)

    # 3. captions: your script (exact words, Telugu or English) or the speech itself
    ctx.p0, ctx.p1 = span(0.35, 0.75)
    cap = style if style and style != "auto" else ("telugu-pop" if language == "te" else "creator")
    if script and script.strip():
        p = reel_ops.script_captions(ctx, p, script=script, style=cap, model=model)
    elif v.get("hasAudio"):
        p = add_captions(ctx, p, language=language or "auto", style=cap, model=model)
        if style in (None, "", "auto") and p["captions"].get("language") == "te":
            p = set_caption_style(ctx, p, "telugu-pop")

    # 4. animations that suit what is said, punch-ins, smooth cuts
    ctx.p0, ctx.p1 = span(0.75, 0.85)
    words = map_words(p) if p["captions"].get("enabled") else []
    total = total_duration(p)
    fx = plan_animations(words, total, amount)
    for f in fx:
        item = make_item("fx", fx=f["fx"], start=f["start"], duration=f["duration"], text=f.get("text", ""),
                         opts=f.get("opts") or {})
        item["auto"] = "auto_reel"
        p["tracks"]["fx"]["items"].append(item)
    if fx:
        ctx.log.append("Animations: " + ", ".join(f"{f['fx']} at {f['start']:.1f}s" for f in fx))
    elif amount != "none":
        ctx.log.append("No animations added (no speech found to place them on)")
    if words and amount in ("some", "lots"):
        p = zoom_on_keywords(ctx, p, every=9.0 if amount == "some" else 6.0)
    p = add_transitions(ctx, p, type="fade", jump_cuts=True)
    p = normalize_audio(ctx, p, target=-14)

    # 5. anything else the instruction asked for
    for k, o in enumerate(planned):
        spec = OPS.get(o["op"])
        if not spec:
            continue
        ctx.p0, ctx.p1 = span(0.85 + 0.15 * k / len(planned), 0.85 + 0.15 * (k + 1) / len(planned))
        try:
            p = spec["fn"](ctx, p, **{kk: vv for kk, vv in (o.get("args") or {}).items() if vv is not None})
        except Exception as e:  # one step failing should not lose the Reel
            ctx.log.append(f"Skipped “{o['op']}”: {e}")
    ctx.p0, ctx.p1 = p0, p1
    p["settings"]["fps"] = 30
    ctx.log.append("Your Reel is ready: press Play to watch, Export to download.")
    return p

