"""Online AI visuals: pictures generated from what you say, animated and placed automatically.

When the computer is online, the auto-editor asks an image service for one picture per important sentence and
shows it as an animated card (slow camera move inside a glass card under your chin), or full screen behind the
text in a text video. Providers, chosen by STUDIO_AI_IMAGES (default "auto"):

  gemini       Google Gemini image model, needs GEMINI_API_KEY (Google AI Studio). Paid per image beyond any free tier.
  openai       OpenAI image model, needs OPENAI_API_KEY. Paid per image.
  pollinations Free, no key (image.pollinations.ai). Rate-limited; quality varies; prompts leave your computer.
  off          Never go online.

"auto" uses Gemini if its key is set, else OpenAI if its key is set, else the free service. Keys live only in the
server's environment (never in the browser). Every failure (offline, quota, refusal) is logged and the edit
carries on without that picture. Pictures are cached, so a re-edit does not pay twice.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..config import DATA_DIR

CACHE = DATA_DIR / "cache" / "ai-images"
GEMINI_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
OPENAI_MODEL = os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-1")
TIMEOUT = float(os.environ.get("STUDIO_AI_TIMEOUT", "90"))
FREE_GAP = float(os.environ.get("STUDIO_FREE_IMAGE_GAP", "46"))   # seconds between free-tier requests
FREE_LIMIT = int(os.environ.get("STUDIO_FREE_IMAGE_LIMIT", "4"))    # pictures per video on the free tier
_LAST: dict[str, float] = {}

STYLE_LOOK = {
    "sql": "clean isometric 3D illustration, glowing database tables and data flowing between them, dark navy background, neon cyan and violet accents",
    "meta-ads": "modern 3D illustration for a digital-advertising lesson, phone screens, audience icons, charts, violet and pink gradient",
    "marketing": "colourful modern 3D illustration for a social-media marketing lesson, phone, likes, growth arrows",
    "dashboard": "sleek 3D illustration of analytics dashboards and charts, dark UI, soft glow",
    "business": "premium product-commercial style 3D scene, bold colours, studio lighting",
    "personal": "warm, elegant lifestyle illustration, soft light",
    "story": "cinematic illustration, soft film light, rich colours",
    "ai-explainer": "futuristic 3D illustration of AI, glowing neural shapes, violet and cyan",
    "educational": "premium modern 3D illustration for an educational video, colourful, clean background",
}


def provider() -> str:
    want = os.environ.get("STUDIO_AI_IMAGES", "auto").strip().lower()
    if want in ("off", "none", "0", "false"):
        return "off"
    if want in ("gemini", "openai", "pollinations"):
        return want
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return "pollinations"


def status() -> dict:
    p = provider()
    notes = {"off": "Online visuals are off (STUDIO_AI_IMAGES=off).",
             "gemini": f"Google Gemini ({GEMINI_MODEL}); billed to your Google AI account.",
             "openai": f"OpenAI ({OPENAI_MODEL}); billed to your OpenAI account.",
             "pollinations": f"Free service (Pollinations), no key; about 1 picture per 45 s, so up to {FREE_LIMIT} per video."}
    return {"provider": p, "note": notes[p]}


def _http(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = TIMEOUT) -> tuple[bytes, str]:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "reel-studio", **(headers or {})},
                                 method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def _gemini(prompt: str, aspect: str) -> bytes:
    key = os.environ.get("GEMINI_API_KEY", "")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}}
    raw, _ = _http(url, json.dumps(body).encode(), {"Content-Type": "application/json", "x-goog-api-key": key})
    j = json.loads(raw)
    for cand in j.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    raise RuntimeError("Gemini returned no image" + (f" ({j.get('promptFeedback')})" if j.get("promptFeedback") else ""))


def _openai(prompt: str, aspect: str) -> bytes:
    key = os.environ.get("OPENAI_API_KEY", "")
    size = {"9:16": "1024x1536", "16:9": "1536x1024"}.get(aspect, "1024x1024")
    body = {"model": OPENAI_MODEL, "prompt": prompt, "size": size, "n": 1}
    raw, _ = _http("https://api.openai.com/v1/images/generations", json.dumps(body).encode(),
                   {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    d = (json.loads(raw).get("data") or [{}])[0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        return _http(d["url"])[0]
    raise RuntimeError("OpenAI returned no image")


def _pollinations(prompt: str, aspect: str) -> bytes:
    w, h = {"9:16": (768, 1344), "16:9": (1344, 768)}.get(aspect, (1024, 1024))
    q = urllib.parse.urlencode({"width": w, "height": h, "nologo": "true", "private": "true", "safe": "true"})
    raw, ctype = _http(f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?{q}")
    if not ctype.startswith("image/") or len(raw) < 2000:
        raise RuntimeError("the free image service returned no picture")
    return raw


PROVIDERS = {"gemini": _gemini, "openai": _openai, "pollinations": _pollinations}


def generate(prompt: str, aspect: str = "9:16", which: str | None = None) -> Path:
    """One picture for `prompt` (cached on disk). Raises with a readable reason when it cannot."""
    which = which or provider()
    if which == "off":
        raise RuntimeError("online visuals are off")
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(json.dumps([which, GEMINI_MODEL, OPENAI_MODEL, prompt, aspect]).encode()).hexdigest()[:20]
    out = CACHE / f"{key}.png"
    if out.is_file() and out.stat().st_size > 500:
        return out
    last = None
    for attempt in range(4):
        if which == "pollinations":   # free tier: about one picture per 45 s per network
            wait = _LAST.get(which, 0) + FREE_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
        try:
            _LAST[which] = time.time()
            data = PROVIDERS[which](prompt, aspect)
            out.write_bytes(data)
            return out
        except urllib.error.HTTPError as e:
            body = e.read()[:400].decode("utf8", "replace")
            last = RuntimeError(f"{which}: HTTP {e.code} {body.strip()[:160]}")
            if e.code in (402, 429):   # rate limit: wait as long as the service asks, then try again
                m = re.search(r"[Rr]etry after (\d+)", body)
                time.sleep(min(60, int(m.group(1)) + 1) if m else FREE_GAP)
                continue
            if e.code in (400, 401, 403):
                break
        except Exception as e:  # network down, timeout, bad response
            last = RuntimeError(f"{which}: {e}")
        time.sleep(1.5 * (attempt + 1))
    raise last or RuntimeError("image generation failed")


# picture looks from the reel animation library ("Style" rows): the prompt asks for that look
LOOKS = {
    "photo": "realistic photo, natural light",
    "whiteboard": "whiteboard marker drawing, black lines on white, hand-drawn explainer style",
    "paper-cut": "paper cut-out collage, torn coloured paper layers, handmade texture",
    "2d-character": "flat 2D cartoon character illustration, friendly, bold shapes",
    "3d-object": "single 3D object on a plain background, studio render, centred",
    "isometric": "isometric 3D scene, small world seen from an angle, clean pastel colours",
    "stop-motion": "stop-motion photography of real objects on a desk, handmade",
}


def scene_prompt(sentence: str, style: str, look_name: str | None = None) -> str:
    look = LOOKS.get(look_name or "") or STYLE_LOOK.get(style, STYLE_LOOK["educational"])
    s = re.sub(r"\s+", " ", sentence).strip()[:220]
    return (f"{look}. The picture shows: {s}. No text, no letters, no words, no logos, no watermark. "
            f"High detail, centred subject, plenty of space around it.")


def sentences(words: list[dict], min_words: int = 5) -> list[dict]:
    """Timed sentences from timed words (punctuation or a pause ends one)."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        gap = (words[i + 1]["start"] - w["end"]) if i + 1 < len(words) else 9
        if re.search(r"[.!?।]$", w["text"]) or gap > 0.7 or len(cur) >= 24:
            if len(cur) >= min_words:
                out.append({"text": " ".join(x["text"] for x in cur), "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur = []
    return out
