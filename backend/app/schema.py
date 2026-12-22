"""The project document.

A project is a plain JSON document (dicts/lists) so the browser and the server share the
same shape with no translation layer. `normalize_project` fills defaults, so older or
partial documents (from the UI, the assistant or tests) are always safe to render.

Time units are seconds. Clip `in`/`out` are source times. Caption words are stored in
source time (assetId + seconds) and mapped through the timeline at render time.
"""
from __future__ import annotations

import copy
import time
import uuid

ASPECTS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}


def uid(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:10]


DEFAULT_COLOR = {
    "exposure": 0, "brightness": 0, "contrast": 0, "saturation": 0,
    "highlights": 0, "shadows": 0, "temperature": 0, "tint": 0,
    "sharpen": 0, "denoise": 0, "vignette": 0, "grain": 0,
    "skin": 0, "lowLight": 0, "glow": 0,
    "look": "none", "lookIntensity": 1.0,
    "auto": None,  # filled by vision.analyze: {"gain": [r,g,b], "black": x, "white": y, "gamma": g}
}

DEFAULT_TRANSFORM = {
    "fit": "fill",  # fill (cover + crop) | fit (contain, background fills the rest) | custom | panel
    "panel": {"y": 0.0, "h": 0.4},  # panel: the clip covers this band (fractions of the canvas height)
    "scale": 1.0, "x": 0.0, "y": 0.0,  # custom: scale relative to "fit", x/y offset as fraction of canvas
    "rotation": 0.0, "flipH": False,
    "crop": {"l": 0.0, "t": 0.0, "r": 0.0, "b": 0.0},  # fractions of the source frame
}

DEFAULT_ENHANCE = {
    "stabilize": 0,      # 0 = off, 1..10 smoothing strength (vid.stab two-pass, cached)
    "tilt": 0.0,         # degrees to rotate to straighten (set by the tilt analysis or by hand)
    "reframe": None,     # {"cx": 0..1, "cy": 0..1, "zoom": >=1} subject-centred reframing
}

DEFAULT_BACKGROUND = {
    "mode": "none",      # none | blur | replace | chroma | dim
    "blur": 18,          # background blur strength (segmentation)
    "color": "#101014",  # replace colour
    "image": None,       # replace with an image asset id
    "keyColor": "#00d000", "similarity": 0.18, "blend": 0.06,  # chroma key
}

DEFAULT_CLIP = {
    "id": "", "assetId": "", "in": 0.0, "out": 0.0,
    "speed": 1.0, "volume": 1.0, "muted": False,
    "transform": DEFAULT_TRANSFORM, "color": DEFAULT_COLOR,
    "enhance": DEFAULT_ENHANCE, "background": DEFAULT_BACKGROUND,
    "transition": None,  # {"type": "fade", "duration": 0.5}: transition INTO this clip
}

DEFAULT_OVERLAY_CLIP = {**DEFAULT_CLIP, "start": 0.0,
                        "transform": {**DEFAULT_TRANSFORM, "fit": "custom", "scale": 0.45, "x": 0.22, "y": -0.25}}

DEFAULT_AUDIO_CLIP = {
    "id": "", "assetId": "", "start": 0.0, "in": 0.0, "out": 0.0,
    "volume": 0.25, "fadeIn": 1.0, "fadeOut": 1.5, "duck": True, "role": "music",  # music | voiceover
}

DEFAULT_TEXT = {
    "id": "", "start": 0.0, "duration": 2.5,
    "type": "title",   # title | lowerThird | popup | callout | keyword | intro | outro | plain
    "text": "Your title", "subtext": "",
    "x": 0.5, "y": 0.3,  # centre, fractions of the canvas
    "anchor": "none",  # none | face (keyword floats above the speaker's head, from the face track)
    "font": "Montserrat", "bold": True, "size": 84,
    "color": "#FFFFFF", "accent": "#FFD400", "bg": "none",  # none | box | pill | bar
    "bgColor": "#000000", "bgOpacity": 0.6, "outline": 4, "shadow": 2,
    "animIn": "pop", "animOut": "fade", "animDuration": 0.4, "direction": "up",
    "easing": "ease-out",  # linear | ease-out | ease-in | ease-in-out | overshoot | spring
    "emphasis": "none",  # none | pulse | float | wiggle | shake | rotate | blink | glow | shine | ticker (while on screen)
    "layer": 0,
}

DEFAULT_STICKER = {
    "id": "", "start": 0.0, "duration": 2.0,
    "shape": "arrow",  # arrow | pointer | star | heart | check | cross | circle | burst | sparkle | fire | like | bell
    "x": 0.5, "y": 0.5, "size": 160, "rotation": 0.0,
    "color": "#FFD400", "outline": "#000000",
    "anim": "pop",  # pop | bounce | slide | fade | pulse | spin | point | drop | zoom | flip | float | wiggle | shake | rotate | blink
    "direction": "left", "animDuration": 0.35, "layer": 1,
}

DEFAULT_EFFECT = {
    "id": "", "start": 0.0, "duration": 1.0,
    "type": "punchIn",  # punchIn | zoomIn | zoomOut | shake | flash | blurIn | flashWhite
    "amount": 1.25, "x": 0.5, "y": 0.42,  # zoom focus (fraction of canvas)
}

DEFAULT_FX = {
    "id": "", "start": 0.0, "duration": 3.0,
    "fx": "orbit",   # one of the 51 effects in fx/catalog.py ("base:look" for a named look)
    "text": "",      # most effects' main text; several items joined with "|"
    "opts": {},      # other options of that effect (see fx/catalog.py)
}

DEFAULT_CAPTION_STYLE = {
    "preset": "creator",
    "font": "Montserrat", "bold": True, "size": 78, "uppercase": True,
    "color": "#FFFFFF", "hlColor": "#FFD400", "activeColor": "#FFD400", "highlightActive": True,
    "outline": 6, "outlineColor": "#000000", "shadow": 3,
    "bg": "none", "bgColor": "#000000", "bgOpacity": 0.55,
    "position": 0.72,  # vertical centre of the caption block, fraction of the canvas height
    "animation": "pop",  # word | karaoke | pop | bounce | slide | fade | typewriter | phrase | none
    "mode": "words",     # words (from speech) | phrases (from your script, see captions/script.py)
    "maxWords": 3, "maxChars": 22, "hlScale": 1.18, "lines": 1,
    "fillOpacity": None,  # 0 = hollow letters (outline only); the spoken word is always filled
    "glow": False,        # soft glow around the outline
    "pillText": None,     # text colour of the spoken word on its "pill" box
}

DEFAULT_CAPTIONS = {
    "enabled": True, "language": "auto", "model": None,
    "words": [],  # {"id","assetId","start","end","text","hl","conf"}
    "style": DEFAULT_CAPTION_STYLE,
}

DEFAULT_AUDIO = {
    "voice": {
        "denoise": "off",  # off | light | strong | ai (RNNoise if the model is installed)
        "dereverb": 0.0,   # 0..1 downward expansion of room tails
        "clarity": 0.0,    # 0..1 presence/air lift + mud cut
        "deess": False,
        "compress": False,
        "eq": [0, 0, 0, 0, 0],  # dB at 80 Hz, 250 Hz, 1 kHz, 4 kHz, 10 kHz
        "volume": 1.0,
        "preset": None,    # "reel": the fixed SQL-Reel voice chain (audio/enhance.py)
    },
    "normalize": {"enabled": True, "target": -14.0, "truePeak": -1.0},
    "duckAmount": 0.6,   # 0..1 how much music dips under speech
    "fadeIn": 0.0, "fadeOut": 0.0,
}

DEFAULT_SETTINGS = {
    "aspect": "9:16", "width": 1080, "height": 1920, "fps": 30,
    "bg": {"mode": "blur", "color": "#000000", "blur": 40},  # what fills space in "fit" clips
    "fadeIn": 0.0, "fadeOut": 0.0,  # video fade from/to black at the ends
}

# Split-screen SQL Reel template (render/workbench.py draws it, assistant/sql_reel.py fills it)
DEFAULT_WORKBENCH = {
    "enabled": False,
    "split": 0.40,           # height of the face panel (fraction of the canvas)
    "grow": 0.65,            # Workbench height while keywords are explained
    "title": "MySQL Workbench",
    "kicker": "SQL INTERVIEW QUESTION",
    "screen": "sql",          # sql | chat | dashboard | ads (render/workbench.py, render/screens.py)
    "question": "",
    "hook": "",              # unspoken opening line from the script, shown above the question
    "tables": [],            # [{"name", "columns": [...], "rows": [[...], ...]}]
    "query": "",
    "challenge": "",
    "follow": "Follow for more SQL interview questions",
    "handle": "",
    "labels": {},            # keyword → short label override, e.g. {"GROUP BY": "one row per dept"}
    "result": None,          # {"columns", "rows", "error"} — from running the query (SQLite)
    "events": {},             # resolved timing, see assistant/sql_reel.py
    # AI chat screen
    "prompt": "", "answer": "",
    # marketing dashboard: kpis [{label, value, delta}], chart {label, values, labels}, bars {label, items [[name, v]]}
    "kpis": [], "chart": {}, "bars": {}, "insight": "",
    # ads screen (generic): campaigns [{name, budget, results, cpr, on}], ad {headline, text, cta, page}
    "campaigns": [], "ad": {},
}


DEFAULT_TRACK = {"muted": False, "hidden": False, "locked": False}
TRACK_KEYS = {"main": "clips", "overlay": "clips", "audio": "clips",
              "text": "items", "stickers": "items", "effects": "items", "fx": "items"}


def _merge(defaults, value):
    """Deep-merge `value` over `defaults` (dicts only); unknown keys are kept."""
    if isinstance(defaults, dict) and isinstance(value, dict):
        out = copy.deepcopy(defaults)
        for k, v in value.items():
            out[k] = _merge(defaults.get(k), v) if k in defaults else v
        return out
    return copy.deepcopy(defaults if value is None else value)


def _merge_item(defaults, item, prefix):
    out = _merge(defaults, item)
    if not out.get("id"):
        out["id"] = uid(prefix)
    return out


def new_project(name: str = "Untitled reel", aspect: str = "9:16") -> dict:
    w, h = ASPECTS.get(aspect, ASPECTS["9:16"])
    now = time.time()
    return normalize_project({
        "id": uid("p_"), "name": name, "created": now, "updated": now,
        "settings": {"aspect": aspect, "width": w, "height": h},
    })


def normalize_project(p: dict) -> dict:
    p = copy.deepcopy(p)
    p.setdefault("id", uid("p_"))
    p.setdefault("name", "Untitled reel")
    p.setdefault("version", 1)
    p.setdefault("created", time.time())
    p.setdefault("updated", time.time())
    p["settings"] = _merge(DEFAULT_SETTINGS, p.get("settings") or {})
    s = p["settings"]
    if s["aspect"] in ASPECTS and not (p.get("settings") or {}).get("_customSize"):
        s["width"], s["height"] = ASPECTS[s["aspect"]]
    s["fps"] = 60 if int(s.get("fps") or 30) >= 50 else int(s.get("fps") or 30)
    p.setdefault("assets", {})
    tracks = p.get("tracks") or {}
    out_tracks = {}
    for name, key in TRACK_KEYS.items():
        t = _merge(DEFAULT_TRACK, tracks.get(name) or {})
        items = (tracks.get(name) or {}).get(key) or []
        if name == "main":
            t[key] = [_merge_item(DEFAULT_CLIP, c, "c_") for c in items]
        elif name == "overlay":
            t[key] = [_merge_item(DEFAULT_OVERLAY_CLIP, c, "o_") for c in items]
        elif name == "audio":
            t[key] = [_merge_item(DEFAULT_AUDIO_CLIP, c, "a_") for c in items]
        elif name == "text":
            t[key] = [_merge_item(DEFAULT_TEXT, c, "t_") for c in items]
        elif name == "stickers":
            t[key] = [_merge_item(DEFAULT_STICKER, c, "s_") for c in items]
        elif name == "effects":
            t[key] = [_merge_item(DEFAULT_EFFECT, c, "e_") for c in items]
        elif name == "fx":
            t[key] = [_merge_item(DEFAULT_FX, c, "x_") for c in items]
        out_tracks[name] = t
    p["tracks"] = out_tracks
    caps = _merge(DEFAULT_CAPTIONS, p.get("captions") or {})
    caps["words"] = [{**{"hl": False, "conf": 1.0}, **w, "id": w.get("id") or uid("w_")} for w in caps.get("words") or []]
    p["captions"] = caps
    p["audio"] = _merge(DEFAULT_AUDIO, p.get("audio") or {})
    p["workbench"] = _merge(DEFAULT_WORKBENCH, p.get("workbench") or {})
    if len(p["audio"]["voice"]["eq"]) != 5:
        p["audio"]["voice"]["eq"] = [0, 0, 0, 0, 0]
    return p


def make_clip(asset: dict, **kw) -> dict:
    c = {"assetId": asset["id"], "in": 0.0, "out": float(asset.get("duration") or 0), **kw}
    return _merge_item(DEFAULT_CLIP, c, "c_")


def make_item(kind: str, **kw) -> dict:
    defaults = {"text": DEFAULT_TEXT, "stickers": DEFAULT_STICKER, "effects": DEFAULT_EFFECT, "fx": DEFAULT_FX,
                "audio": DEFAULT_AUDIO_CLIP, "overlay": DEFAULT_OVERLAY_CLIP}[kind]
    return _merge_item(defaults, kw, kind[0] + "_")
