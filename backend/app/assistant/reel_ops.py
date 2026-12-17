"""Operations for script-driven Reels (the "SQL Interview Reel" workflow).

Registered into the same operation list as ops.py, so the UI buttons and the AI
assistant share them.
"""
from __future__ import annotations

import copy

from .. import storage
from ..captions import script as sc
from ..captions.ass import CAPTION_PRESETS
from ..captions.fonts import is_telugu
from ..captions.transcribe import transcribe
from ..render.timeline import active_clip, layout, map_words, total_duration
from ..schema import make_item, uid
from .ops import Ctx, _refresh_assets, op, set_caption_style, used_assets


def ensure_timing(ctx: Ctx, project: dict, model: str | None = None) -> None:
    """English-mode transcript used only for timing (cached on the asset as `timing`)."""
    targets = [a for a in used_assets(project) if a.get("hasAudio")]
    for i, a in enumerate(targets):
        tr = a.get("timing")
        if tr and (not model or tr.get("model") == model):
            continue
        p0 = ctx.p0 + (ctx.p1 - ctx.p0) * i / len(targets)
        p1 = ctx.p0 + (ctx.p1 - ctx.p0) * (i + 1) / len(targets)
        res = transcribe(ctx.job, a["path"], float(a.get("duration") or 1), "en", model, p0, p1 * 0.9 + p0 * 0.1)
        storage.update_asset(ctx.pid, a["id"], timing=res)
        ctx.log.append(f"Timed speech in {a.get('name', 'clip')} ({len(res['words'])} words, English mode)")
    _refresh_assets(ctx, project)


def timing_words(project: dict) -> list[dict]:
    """English-mode transcript words mapped onto the timeline (cuts and speed applied)."""
    tmp = copy.deepcopy(project)
    words = []
    for a in used_assets(project):
        for w in (a.get("timing") or {}).get("words", []):
            words.append({"id": uid("w_"), "assetId": a["id"], "start": w["start"], "end": w["end"], "text": w["text"]})
    tmp["captions"]["words"] = words
    return map_words(tmp)


def timeline_to_source(placed, t: float) -> tuple[str, float] | None:
    pl = active_clip(placed, t)
    if not pl:
        return None
    return pl.clip["assetId"], pl.to_source(min(max(t, pl.start), pl.end - 1e-3))


def wrap_lines(text: str, family: str, size: float, width: float) -> str:
    """Insert line breaks so text fits `width` px (libass is set not to wrap on its own)."""
    from ..captions.fonts import font_for, text_width
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            cand = f"{line} {word}".strip()
            if line and sum(text_width(w, font_for(w, family), size, False) for w in cand.split()) + size * 0.25 * cand.count(" ") > width:
                out.append(line)
                line = word
            else:
                line = cand
        out.append(line)
    return "\n".join(out)


def _card(text: str, start: float, duration: float, y: float, role: str) -> dict:
    text = wrap_lines(text, "Inter Black", 82, 1080 * 0.78)
    return make_item("text", type="title", text=text, start=max(0.0, start), duration=max(1.0, duration),
                     y=y, size=82, font="Inter Black", bold=False, bg="box", bgColor="#111318", bgOpacity=0.82,
                     outline=0, shadow=0, animIn="pop", animOut="fade", auto="script", role=role)


@op("script_captions", "Captions from your own script, timed to your speech; unspoken lines become on-screen cards.",
    {"script": "the script text, one caption line per line ([card]/[challenge]/[outro] tags, *word* = highlight)",
     "style": "caption style (default sqlreel)", "model": "whisper size for timing (default: server setting)"})
def script_captions(ctx: Ctx, p: dict, script: str | None = None, style: str | None = "sqlreel",
                    model: str | None = None) -> dict:
    sdoc = p.setdefault("script", {})
    if script is not None:
        if script != sdoc.get("text"):
            sdoc["overrides"] = {}
        sdoc["text"] = script
    text = sdoc.get("text") or ""
    lines = sc.parse_script(text)
    if not lines:
        raise ValueError("Paste your script first (one caption line per line).")
    ctx.progress(0.02, "Timing your speech")
    sub = Ctx(ctx.job, ctx.pid, ctx.log, ctx.p0, ctx.p0 + (ctx.p1 - ctx.p0) * 0.85)
    ensure_timing(ctx=sub, project=p, model=model)
    placed = layout(p)
    words = timing_words(p)
    ctx.progress(0.9, "Matching script lines to speech")
    aligned = sc.align(lines, words)
    # manual fixes from the script editor: {index: {start, end, spoken}}
    for k, ov in (sdoc.get("overrides") or {}).items():
        i = int(k)
        if 0 <= i < len(aligned) and aligned[i]["text"] == ov.get("text", aligned[i]["text"]):
            if ov.get("spoken") is False:
                aligned[i].update(spoken=False, start=None, end=None, span=None)
            elif ov.get("start") is not None and ov.get("end") is not None:
                aligned[i].update(spoken=True, start=float(ov["start"]), end=float(ov["end"]), span=None)

    if style:
        set_caption_style(ctx, p, style)
    cst = p["captions"]["style"]
    width = p["settings"]["width"] * 0.86
    cap_words = []
    for ln in aligned:
        if not ln["spoken"] or ln["tag"] == "card":
            continue
        times = sc.time_tokens(ln, words)
        toks = [dict(t, i=k) for k, t in enumerate(ln["tokens"])]
        for ph in sc.phrase_split(toks, cst["font"], float(cst["size"]), bool(cst.get("bold")), width,
                                  int(cst.get("lines") or 2)):
            for j, tok in enumerate(ph):
                s, e = times[tok["i"]]
                src = timeline_to_source(placed, (s + e) / 2)
                if not src:
                    continue
                aid, mid = src
                half = (e - s) / 2
                cap_words.append({"id": uid("w_"), "assetId": aid, "start": mid - half, "end": mid + half,
                                  "text": tok["text"], "hl": tok["hl"], "conf": 1.0, "br": j == len(ph) - 1})
    p["captions"]["words"] = cap_words
    p["captions"]["enabled"] = True
    p["captions"]["language"] = "te" if any(is_telugu(ln["text"]) for ln in lines) else "en"

    # unspoken lines → cards: before the first spoken line = opening card, after the last = end card
    p["tracks"]["text"]["items"] = [t for t in p["tracks"]["text"]["items"] if t.get("auto") != "script"]
    total = total_duration(p)
    spoken_idx = [i for i, ln in enumerate(aligned) if ln["spoken"]]
    first = aligned[spoken_idx[0]]["start"] if spoken_idx else total
    last = aligned[spoken_idx[-1]]["end"] if spoken_idx else 0.0
    opening = [ln["text"] for i, ln in enumerate(aligned) if not ln["spoken"] and (not spoken_idx or i < spoken_idx[0])]
    ending = [ln["text"] for i, ln in enumerate(aligned) if not ln["spoken"] and spoken_idx and i > spoken_idx[-1]]
    middle = [(i, ln) for i, ln in enumerate(aligned) if not ln["spoken"] and spoken_idx and spoken_idx[0] < i < spoken_idx[-1]]
    wb = p.get("workbench") or {}
    if opening and not wb.get("enabled"):  # with the Workbench template, the question card shows it instead
        p["tracks"]["text"]["items"].append(_card("\n".join(opening), 0.0, max(2.0, first), 0.2, "opening"))
    if ending:
        p["tracks"]["text"]["items"].append(_card("\n".join(ending), max(last, total - 3.0), total - max(last, total - 3.0), 0.2, "ending"))
    for i, ln in middle:
        prev = max((aligned[k]["end"] for k in spoken_idx if k < i), default=0.0)
        p["tracks"]["text"]["items"].append(_card(ln["text"], prev, 2.5, 0.2, "middle"))
    sdoc["lines"] = [{"text": ln["text"], "tag": ln["tag"], "spoken": ln["spoken"],
                      "start": ln["start"], "end": ln["end"]} for ln in aligned]
    sdoc["opening"], sdoc["ending"] = opening, ending
    n_sp = len(spoken_idx)
    ctx.log.append(f"Script captions: {n_sp} of {len(aligned)} lines matched to speech, {len(cap_words)} words"
                   + (f"; {len(aligned) - n_sp} unspoken line(s) shown as on-screen text" if n_sp < len(aligned) else ""))
    return p


@op("check_retakes", "Find retakes and slips: repeated phrases, stretched words and long pauses mid-thought.",
    {"model": "whisper size for timing (optional)"})
def check_retakes(ctx: Ctx, p: dict, model: str | None = None) -> dict:
    ensure_timing(ctx, p, model)
    from ..audio.retakes import find_issues
    issues = find_issues(timing_words(p))
    p.setdefault("review", {})["retakes"] = issues
    ctx.log.append(f"Retake check: {len(issues)} thing(s) to look at" if issues else "Retake check: no retakes or slips found")
    return p


@op("add_fx", "Add one of the 51 video effects (orbit, spotlight, backdrop-word, glass-widgets, headline-wall, "
    "liquid-glass-graph, place-in-grid, …) on the FX track.",
    {"fx": "effect name or alias (see the FX library)", "start": "seconds on the timeline",
     "at_word": "start when this word is said (uses captions)", "duration": "seconds (default 3)",
     "text": "the effect's text (items joined with |)", "opts": "other options of that effect"})
def add_fx(ctx: Ctx, p: dict, fx: str = "orbit", start: float | None = None, at_word: str | None = None,
           duration: float = 3.0, text: str = "", opts: dict | None = None) -> dict:
    from ..fx import engine
    name = fx.lower().strip().lstrip("/").replace(" ", "-")
    name = engine.ALIASES.get(name, name)
    if name in engine.LOOK_NAMES:
        base, look = engine.LOOK_NAMES[name]
        name = "glitter-spotlight" if base == "spotlight" and look == "sparkle" else f"{base}:{look}"
    if name.split(":")[0] not in engine.EFFECTS and name != "glitter-spotlight":
        raise ValueError(f"Unknown effect {fx!r}")
    if at_word:
        w0 = sc.norm(at_word.split()[0])
        hit = next((w for w in map_words(p) if sc.norm(w["text"]) == w0), None)
        if hit:
            start = hit["start"] - 0.1
        else:
            ctx.log.append(f"“{at_word}” is not in the captions; placed the effect at {start or 1.0:.1f}s")
    start = max(0.0, float(start if start is not None else 1.0))
    total = total_duration(p)
    dur = max(0.5, min(float(duration or 3.0), max(0.5, total - start)))
    item = make_item("fx", fx=name, start=round(start, 3), duration=round(dur, 3), text=text or "", opts=opts or {})
    p["tracks"]["fx"]["items"].append(item)
    ctx.log.append(f"Added the {name} effect at {start:.1f}s for {dur:.1f}s")
    return p


__all__ = ["ensure_timing", "timing_words", "CAPTION_PRESETS"]
