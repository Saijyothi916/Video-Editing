"""Edit operations: the single vocabulary shared by UI buttons and the AI assistant.

Each operation takes the project and returns a modified copy, logging what it did.
Operations that need media understanding (transcripts, silence maps, face tracks) compute
and cache it on the asset first, so repeated use is instant.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Callable

from .. import ffutil, storage
from ..audio import silence as silence_mod
from ..audio.enhance import PRESETS as AUDIO_PRESETS
from ..captions import keywords as kw
from ..captions.ass import CAPTION_PRESETS
from ..captions.transcribe import transcribe
from ..render.geometry import clip_geometry
from ..render.graph import TRANSITIONS
from ..render.timeline import layout, map_words, total_duration
from ..schema import ASPECTS, make_item, uid
from ..vision.analyze import analyze_asset
from ..vision.luts import LOOKS


@dataclass
class Ctx:
    job: object
    pid: str
    log: list[str] = field(default_factory=list)
    p0: float = 0.0
    p1: float = 1.0

    def assets(self) -> dict:
        return storage.load_assets(self.pid)

    def progress(self, frac: float, msg: str | None = None) -> None:
        self.job.update(self.p0 + (self.p1 - self.p0) * frac, msg)


OPS: dict[str, dict] = {}


def op(name: str, desc: str, params: dict | None = None):
    def deco(fn: Callable):
        OPS[name] = {"fn": fn, "desc": desc, "params": params or {}}
        return fn
    return deco


def used_assets(project: dict, kinds=("video", "audio")) -> list[dict]:
    assets = project.get("assets") or {}
    seen, out = set(), []
    for c in project["tracks"]["main"]["clips"]:
        a = assets.get(c["assetId"])
        if a and a["id"] not in seen and a.get("kind") in kinds:
            seen.add(a["id"])
            out.append(a)
    return out


def _refresh_assets(ctx: Ctx, project: dict) -> dict:
    project["assets"] = ctx.assets()
    return project


# ------------------------------------------------------------------ analysis helpers

def ensure_transcripts(ctx: Ctx, project: dict, language: str = "auto", model: str | None = None) -> None:
    targets = [a for a in used_assets(project) if a.get("hasAudio")]
    for i, a in enumerate(targets):
        tr = a.get("transcript")
        want_lang = None if language in (None, "", "auto") else language
        if tr and (want_lang is None or tr.get("language") == want_lang) and (not model or tr.get("model") == model):
            continue
        sub = Ctx(ctx.job, ctx.pid, ctx.log, ctx.p0 + (ctx.p1 - ctx.p0) * i / len(targets),
                  ctx.p0 + (ctx.p1 - ctx.p0) * (i + 1) / len(targets))
        res = transcribe(ctx.job, a["path"], float(a.get("duration") or 1), language, model, sub.p0, sub.p1)
        storage.update_asset(ctx.pid, a["id"], transcript=res)
        ctx.log.append(f"Transcribed {a.get('name', 'clip')} ({res['language']}, {len(res['words'])} words)")
    _refresh_assets(ctx, project)


def ensure_analysis(ctx: Ctx, project: dict) -> None:
    targets = [a for a in used_assets(project, ("video",)) if not a.get("analysis")]
    for i, a in enumerate(targets):
        class Sub:
            def update(_s, p=None, m=None):
                ctx.progress((i + (p or 0)) / len(targets), m)
        res = analyze_asset(Sub(), a["path"], float(a.get("duration") or 1))
        storage.update_asset(ctx.pid, a["id"], analysis=res)
        ctx.log.append(f"Analysed {a.get('name', 'clip')}: colour, face track, horizon")
    _refresh_assets(ctx, project)


def ensure_silences(ctx: Ctx, project: dict, min_silence: float) -> dict:
    out = {}
    for a in used_assets(project):
        if not a.get("hasAudio"):
            continue
        cached = a.get("silences")
        if cached and abs(cached.get("min", 0) - min_silence) < 1e-3:
            out[a["id"]] = cached["silences"]
            continue
        res = silence_mod.detect_silences(a["path"], min_silence)
        storage.update_asset(ctx.pid, a["id"], silences={"min": min_silence, **res})
        out[a["id"]] = res["silences"]
    return out


def _all_clips(project: dict):
    return project["tracks"]["main"]["clips"] + project["tracks"]["overlay"]["clips"]


# ------------------------------------------------------------------ operations

@op("remove_silences", "Cut pauses and silent parts out of the main track (jump cuts).",
    {"min_silence": "seconds of quiet that counts as a pause (default 0.5)",
     "padding": "seconds kept either side of each cut (default 0.12)"})
def remove_silences(ctx: Ctx, p: dict, min_silence: float = 0.5, padding: float = 0.12) -> dict:
    ctx.progress(0.1, "Finding pauses")
    sil = ensure_silences(ctx, p, float(min_silence))
    before = total_duration(p)
    p, removed = silence_mod.remove_silences(p, sil, pad=float(padding))
    ctx.log.append(f"Removed {removed:.1f}s of pauses ({before:.1f}s → {total_duration(p):.1f}s)")
    return p


@op("add_captions", "Transcribe speech and add word-timed animated captions with keyword highlights.",
    {"language": "auto | en | te", "style": f"one of {list(CAPTION_PRESETS)}",
     "model": "whisper size: tiny|base|small|medium|large-v3 (optional)", "highlight": "true to colour keywords"})
def add_captions(ctx: Ctx, p: dict, language: str = "auto", style: str | None = None, model: str | None = None,
                 highlight: bool = True) -> dict:
    ensure_transcripts(ctx, p, language, model)
    words = []
    for a in used_assets(p):
        for w in (a.get("transcript") or {}).get("words", []):
            words.append({"id": uid("w_"), "assetId": a["id"], "start": w["start"], "end": w["end"],
                          "text": w["text"], "conf": w.get("conf", 1.0), "hl": False})
    p["captions"]["words"] = words
    p["captions"]["enabled"] = True
    p["captions"]["language"] = language
    if style or not p["captions"].get("words"):
        set_caption_style(ctx, p, style or "creator")
    if highlight:
        highlight_keywords(ctx, p)
    ctx.log.append(f"Added {len(words)} caption words")
    return p


@op("set_caption_style", "Switch caption look.", {"style": f"one of {list(CAPTION_PRESETS)}"})
def set_caption_style(ctx: Ctx, p: dict, style: str = "creator") -> dict:
    preset = CAPTION_PRESETS.get(style) or CAPTION_PRESETS["creator"]
    p["captions"]["style"] = {**p["captions"]["style"], "mode": "words", "fillOpacity": None, "glow": False,
                              "pillText": None, **preset,
                              "preset": style if style in CAPTION_PRESETS else "creator"}
    if p["captions"].get("language") == "te":
        p["captions"]["style"]["uppercase"] = False
    ctx.log.append(f"Caption style: {p['captions']['style']['preset']}")
    return p


@op("highlight_keywords", "Colour the most important spoken words (meaning + vocal emphasis).",
    {"ratio": "share of words to highlight (default 0.14)"})
def highlight_keywords(ctx: Ctx, p: dict, ratio: float = 0.14) -> dict:
    words = p["captions"]["words"]
    if not words:
        ctx.log.append("No captions yet: add captions first")
        return p
    by_asset: dict[str, list[int]] = {}
    for i, w in enumerate(words):
        by_asset.setdefault(w["assetId"], []).append(i)
    assets = p.get("assets") or {}
    n = 0
    for aid, idxs in by_asset.items():
        ws = [words[i] for i in idxs]
        emph = None
        a = assets.get(aid)
        if a and a.get("hasAudio"):
            try:
                audio = ffutil.decode_audio(a["path"], sr=16000)
                emph = kw.word_emphasis(audio, 16000, ws)
            except Exception:
                emph = None
        picks = set(kw.pick_keywords(ws, emph, float(ratio)))
        for j, i in enumerate(idxs):
            words[i]["hl"] = j in picks
            n += j in picks
    ctx.log.append(f"Highlighted {n} keywords")
    return p


@op("keywords_above_head", "Float key phrases above the speaker's head (face-tracked), spaced out.",
    {"every": "minimum seconds between floating keywords (default 4.5)"})
def keywords_above_head(ctx: Ctx, p: dict, every: float = 4.5) -> dict:
    if not p["captions"]["words"]:
        add_captions(ctx, p)
    ensure_analysis(ctx, p)
    tl = map_words(p)
    picks = [i for i, w in enumerate(tl) if w.get("hl")]
    if not picks:
        picks = kw.pick_keywords(tl)
    phrases = kw.headline_phrases(tl, picks, float(every))
    p["tracks"]["text"]["items"] = [t for t in p["tracks"]["text"]["items"] if t.get("type") != "keyword"]
    for ph in phrases:
        p["tracks"]["text"]["items"].append(make_item(
            "text", type="keyword", text=ph["text"], start=max(0, ph["start"] - 0.05), duration=1.8,
            anchor="face", x=0.5, y=0.2, size=64, font="Montserrat", color="#FFD400", accent="#FFD400",
            bg="pill", bgColor="#000000", bgOpacity=0.55, outline=0, shadow=3, animIn="pop", animOut="fade",
            animDuration=0.3, layer=1))
    ctx.log.append(f"Added {len(phrases)} floating keywords above the speaker")
    return p


@op("auto_enhance", "Natural auto colour: levels, white balance, low-light lift, gentle sharpening, skin tone.",
    {"strength": "0..1 (default 1)"})
def auto_enhance(ctx: Ctx, p: dict, strength: float = 1.0) -> dict:
    ensure_analysis(ctx, p)
    assets = p["assets"]
    k = max(0.0, min(1.0, float(strength)))
    for c in _all_clips(p):
        a = assets.get(c["assetId"]) or {}
        col = (a.get("analysis") or {}).get("color") or {}
        if col.get("auto"):
            lo, hi = col["auto"]["black"], col["auto"]["white"]
            c["color"]["auto"] = {"black": [x * k for x in lo], "white": [1 - (1 - x) * k for x in hi]}
        sug = col.get("suggest") or {}
        c["color"]["lowLight"] = round(sug.get("lowLight", 0) * k)
        c["color"]["denoise"] = max(c["color"]["denoise"], round(sug.get("denoise", 0) * k))
        c["color"]["sharpen"] = max(c["color"]["sharpen"], round(30 * k))
        c["color"]["skin"] = max(c["color"]["skin"], round(35 * k))
    ctx.log.append("Applied natural auto-enhance (levels, white balance, exposure, clarity, skin tone)")
    return p


@op("set_look", "Apply a colour grade to every clip.", {"look": f"one of {list(LOOKS)}", "intensity": "0..1"})
def set_look(ctx: Ctx, p: dict, look: str = "dslr", intensity: float = 0.7) -> dict:
    look = look if look in LOOKS else "dslr"
    for c in _all_clips(p):
        c["color"]["look"] = look
        c["color"]["lookIntensity"] = max(0.0, min(1.0, float(intensity)))
    ctx.log.append(f"Colour grade: {LOOKS[look]} at {int(float(intensity) * 100)}%")
    return p


@op("adjust_color", "Set colour sliders on every clip (-100..100).",
    {"exposure": "", "contrast": "", "saturation": "", "highlights": "", "shadows": "", "temperature": "",
     "sharpen": "0..100", "denoise": "0..100", "vignette": "0..100", "grain": "0..100", "glow": "0..100",
     "skin": "0..100", "lowLight": "0..100"})
def adjust_color(ctx: Ctx, p: dict, **vals) -> dict:
    keys = {"exposure", "brightness", "contrast", "saturation", "highlights", "shadows", "temperature", "tint",
            "sharpen", "denoise", "vignette", "grain", "glow", "skin", "lowLight"}
    for c in _all_clips(p):
        for k, v in vals.items():
            if k in keys:
                c["color"][k] = max(-100, min(100, float(v)))
    ctx.log.append("Adjusted " + ", ".join(f"{k}={v}" for k, v in vals.items() if k in keys))
    return p


@op("straighten", "Level tilted footage using the speaker's eye line (or the horizon).")
def straighten(ctx: Ctx, p: dict) -> dict:
    ensure_analysis(ctx, p)
    n = 0
    for c in p["tracks"]["main"]["clips"]:
        t = ((p["assets"].get(c["assetId"]) or {}).get("analysis") or {}).get("tilt") or {}
        c["enhance"]["tilt"] = float(t.get("angle") or 0)
        n += bool(t.get("angle"))
    ctx.log.append(f"Straightened {n} clip(s)" if n else "Footage is already level")
    return p


@op("reframe", "Centre the speaker in the frame with natural headroom (crop/zoom only; body is never warped).",
    {"zoom": "extra zoom >= 1 (default 1.0)", "headroom": "where the eyes sit, fraction from top (default 0.38)"})
def reframe(ctx: Ctx, p: dict, zoom: float = 1.0, headroom: float = 0.38) -> dict:
    ensure_analysis(ctx, p)
    W, H = ASPECTS[p["settings"]["aspect"]]
    n = 0
    for c in p["tracks"]["main"]["clips"]:
        a = p["assets"].get(c["assetId"]) or {}
        faces = (a.get("analysis") or {}).get("faces") or {}
        med = faces.get("median")
        if not med or faces.get("coverage", 0) < 0.2:
            continue
        c["transform"]["fit"] = "fill"
        c["enhance"]["reframe"] = {"cx": med["cx"], "cy": 0.5, "zoom": max(1.0, float(zoom))}
        g = clip_geometry(c, a, W, H)
        # eyes sit ~0.12 face-heights above the face-box centre
        eye_v = med["cy"] - med["h"] * 0.12
        _, ev2 = g.norm_src_to_stage2(med["cx"], eye_v)
        # crop centre (stage-2 coords) that puts the eyes at `headroom` of the canvas height
        cy2 = ev2 + (0.5 - float(headroom)) * H / g.scaled_h
        # stage-2 v is affine in source v: solve for the source-normalised centre
        _, a0 = g.norm_src_to_stage2(med["cx"], 0.0)
        _, a1 = g.norm_src_to_stage2(med["cx"], 1.0)
        cy = (cy2 - a0) / (a1 - a0) if abs(a1 - a0) > 1e-6 else 0.5
        c["enhance"]["reframe"]["cy"] = round(cy, 4)
        n += 1
    ctx.log.append(f"Reframed {n} clip(s) around the speaker" if n else "No face found to reframe around")
    return p


@op("stabilize", "Stabilise shaky footage (vid.stab, auto-zoom to hide borders).", {"strength": "1..10 (default 5)"})
def stabilize(ctx: Ctx, p: dict, strength: int = 5) -> dict:
    for c in p["tracks"]["main"]["clips"]:
        c["enhance"]["stabilize"] = max(0, min(10, int(strength)))
    ctx.log.append(f"Stabilisation set to {strength}/10 (processed at export, cached)")
    return p


@op("background", "Optional background effect on the speaker's clips: none, blur (person stays sharp), replace.",
    {"mode": "none | blur | replace | dim (darken background, soft spotlight)", "blur": "strength 5..40", "color": "#hex for replace"})
def background(ctx: Ctx, p: dict, mode: str = "blur", blur: int = 18, color: str | None = None) -> dict:
    for c in p["tracks"]["main"]["clips"]:
        c["background"]["mode"] = mode if mode in ("none", "blur", "replace", "dim", "chroma") else "none"
        c["background"]["blur"] = int(blur)
        if color:
            c["background"]["color"] = color
    ctx.log.append(f"Background: {mode}")
    return p


@op("audio_preset", "Voice processing preset.", {"preset": f"one of {list(AUDIO_PRESETS)}"})
def audio_preset(ctx: Ctx, p: dict, preset: str = "studio") -> dict:
    pr = AUDIO_PRESETS.get(preset) or AUDIO_PRESETS["studio"]
    p["audio"]["voice"].update(copy.deepcopy(pr))
    p["audio"]["normalize"]["enabled"] = True
    ctx.log.append(f"Voice: {preset} (noise reduction, room-tone reduction, clarity, loudness −14 LUFS)")
    return p


@op("normalize_audio", "Loudness-normalise the final mix.", {"target": "LUFS, default -14 (Instagram/YouTube)"})
def normalize_audio(ctx: Ctx, p: dict, target: float = -14) -> dict:
    p["audio"]["normalize"] = {**p["audio"]["normalize"], "enabled": True, "target": float(target)}
    ctx.log.append(f"Loudness target {target} LUFS")
    return p


@op("music_volume", "Set background-music level and ducking under speech.",
    {"volume": "0..1 (default 0.25)", "duck": "0..1 how much music dips under voice"})
def music_volume(ctx: Ctx, p: dict, volume: float = 0.25, duck: float = 0.6) -> dict:
    for m in p["tracks"]["audio"]["clips"]:
        m["volume"] = float(volume)
        m["duck"] = True
    p["audio"]["duckAmount"] = float(duck)
    ctx.log.append(f"Music at {int(float(volume) * 100)}%, ducking {int(float(duck) * 100)}%")
    return p


@op("add_transitions", "Add transitions between clips.",
    {"type": f"one of {list(TRANSITIONS)}", "duration": "seconds (default 0.4)",
     "jump_cuts": "also soften cuts inside one take with a short dissolve (default true)"})
def add_transitions(ctx: Ctx, p: dict, type: str = "fade", duration: float = 0.4, jump_cuts: bool = True) -> dict:
    t = type if type in TRANSITIONS else "fade"
    clips = p["tracks"]["main"]["clips"]
    n = 0
    for i in range(1, len(clips)):
        same = clips[i]["assetId"] == clips[i - 1]["assetId"] and clips[i]["in"] >= clips[i - 1]["out"] - 0.01
        if same:
            if jump_cuts:
                clips[i]["transition"] = {"type": "fade", "duration": 0.12}
                n += 1
        else:
            clips[i]["transition"] = {"type": t, "duration": float(duration)}
            n += 1
    ctx.log.append(f"Added {n} transitions")
    return p


@op("set_aspect", "Change the canvas aspect ratio.", {"aspect": "9:16 | 16:9 | 1:1 | 4:5"})
def set_aspect(ctx: Ctx, p: dict, aspect: str = "9:16") -> dict:
    if aspect not in ASPECTS:
        aspect = "9:16"
    p["settings"]["aspect"] = aspect
    p["settings"]["width"], p["settings"]["height"] = ASPECTS[aspect]
    ctx.log.append(f"Canvas {aspect}")
    return p


@op("zoom_on_keywords", "Add quick punch-in zooms on emphasised words (every few seconds).",
    {"every": "minimum seconds between zooms (default 6)", "amount": "zoom factor (default 1.15)"})
def zoom_on_keywords(ctx: Ctx, p: dict, every: float = 6.0, amount: float = 1.15) -> dict:
    if not p["captions"]["words"]:
        add_captions(ctx, p)
    ensure_analysis(ctx, p)
    tl = map_words(p)
    picks = [i for i, w in enumerate(tl) if w.get("hl")] or kw.pick_keywords(tl)
    W, H = ASPECTS[p["settings"]["aspect"]]
    from ..render.faces import FaceLookup
    faces = FaceLookup(p, layout(p), W, H)
    p["tracks"]["effects"]["items"] = [e for e in p["tracks"]["effects"]["items"] if e.get("type") != "punchIn"]
    last = -1e9
    n = 0
    for i in picks:
        w = tl[i]
        if w["start"] - last < float(every):
            continue
        f = faces.at(w["start"])
        x, y = (f["x"] / W, (f["top"] + f["h"] * 0.5) / H) if f else (0.5, 0.4)
        p["tracks"]["effects"]["items"].append(make_item(
            "effects", type="punchIn", start=max(0, w["start"] - 0.05), duration=min(1.6, w["end"] - w["start"] + 0.9),
            amount=float(amount), x=round(x, 3), y=round(y, 3)))
        last = w["start"]
        n += 1
    ctx.log.append(f"Added {n} punch-in zooms on key words")
    return p


@op("add_title", "Add an animated text graphic.",
    {"text": "", "type": "title | lowerThird | popup | callout | intro | outro", "start": "seconds",
     "duration": "seconds", "subtext": "optional second line"})
def add_title(ctx: Ctx, p: dict, text: str = "Title", type: str = "title", start: float | None = None,
              duration: float = 2.5, subtext: str = "") -> dict:
    total = max(0.5, total_duration(p))
    defaults = {
        "title": dict(y=0.22, size=96, animIn="pop", animOut="fade", bg="none", outline=5, shadow=3),
        "lowerThird": dict(x=0.06, y=0.8, size=58, animIn="slide", direction="left", bg="box", bgOpacity=0.7),
        "popup": dict(y=0.35, size=70, animIn="pop", bg="pill", bgColor="#FFD400", color="#000000", outline=0),
        "callout": dict(y=0.3, size=60, animIn="bounce", bg="box", bgColor="#FFFFFF", color="#111111", outline=0),
        "intro": dict(size=104, animIn="zoom", bgColor="#0B0B12", outline=0),
        "outro": dict(size=96, animIn="pop", bgColor="#0B0B12", outline=0),
    }.get(type, {})
    if start is None:
        start = 0.0 if type in ("intro", "title", "lowerThird") else max(0.0, total - duration) if type == "outro" else 0.0
    if type == "lowerThird" and start == 0:
        start = min(1.0, total * 0.1)
    p["tracks"]["text"]["items"].append(make_item("text", type=type, text=text, subtext=subtext, start=float(start),
                                                  duration=float(duration), **defaults))
    ctx.log.append(f"Added {type} “{text}” at {float(start):.1f}s")
    return p


@op("fade_ends", "Fade video and audio in at the start and out at the end.", {"seconds": "default 0.5"})
def fade_ends(ctx: Ctx, p: dict, seconds: float = 0.5) -> dict:
    s = float(seconds)
    p["settings"]["fadeIn"] = p["settings"]["fadeOut"] = s
    p["audio"]["fadeIn"] = p["audio"]["fadeOut"] = s
    ctx.log.append(f"Fade in/out {s}s")
    return p


@op("set_speed", "Change playback speed of every main clip.", {"speed": "0.25..4"})
def set_speed(ctx: Ctx, p: dict, speed: float = 1.1) -> dict:
    for c in p["tracks"]["main"]["clips"]:
        c["speed"] = max(0.25, min(4.0, float(speed)))
    ctx.log.append(f"Speed ×{speed}")
    return p


@op("professional_reel", "One-tap professional Instagram Reel: 9:16, pauses removed, studio voice, natural "
    "enhance + DSLR grade, level framing, creator captions with highlighted keywords, punch-in zooms, "
    "smooth cuts, −14 LUFS.")
def professional_reel(ctx: Ctx, p: dict, language: str = "auto") -> dict:
    steps = [
        (set_aspect, {"aspect": "9:16"}), (remove_silences, {}), (audio_preset, {"preset": "studio"}),
        (auto_enhance, {}), (set_look, {"look": "dslr", "intensity": 0.6}), (straighten, {}), (reframe, {}),
        (add_captions, {"language": language, "style": "creator"}), (zoom_on_keywords, {}),
        (add_transitions, {"type": "fade", "jump_cuts": True}), (normalize_audio, {"target": -14}),
    ]
    p0, p1 = ctx.p0, ctx.p1
    for i, (fn, args) in enumerate(steps):
        ctx.p0, ctx.p1 = p0 + (p1 - p0) * i / len(steps), p0 + (p1 - p0) * (i + 1) / len(steps)
        ctx.progress(0, fn.__name__.replace("_", " ").capitalize())
        p = fn(ctx, p, **args)
    ctx.p0, ctx.p1 = p0, p1
    p["settings"]["fps"] = 30
    return p


def run_ops(job, pid: str, project: dict, ops: list[dict]) -> dict:
    """Apply a list of {"op": name, "args": {...}} to a project and return the result."""
    p = copy.deepcopy(project)
    p["assets"] = storage.load_assets(pid)
    ctx = Ctx(job, pid)
    for i, o in enumerate(ops):
        spec = OPS.get(o.get("op"))
        if not spec:
            ctx.log.append(f"Skipped unknown operation {o.get('op')!r}")
            continue
        ctx.p0, ctx.p1 = i / len(ops), (i + 1) / len(ops)
        ctx.progress(0, spec["desc"].split(".")[0])
        args = {k: v for k, v in (o.get("args") or {}).items() if v is not None}
        try:
            p = spec["fn"](ctx, p, **args)
        except TypeError:
            p = spec["fn"](ctx, p)
    p.pop("assets", None)
    return {"project": p, "log": ctx.log}


def describe_ops() -> list[dict]:
    return [{"op": k, "description": v["desc"], "params": v["params"]} for k, v in OPS.items()]


# script-driven Reel operations register themselves into OPS
from . import auto_reel, reel_ops, sql_reel  # noqa: E402,F401
