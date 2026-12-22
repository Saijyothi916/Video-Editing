"""Online AI video clips (B-roll) generated from what you say.

Providers, chosen by STUDIO_AI_VIDEO (default "auto" = whichever key is set):

  veo    Google Veo through the Gemini API, needs GEMINI_API_KEY. Model: GEMINI_VIDEO_MODEL.
  sora   OpenAI Sora, needs OPENAI_API_KEY. Model: OPENAI_VIDEO_MODEL.
  off    Never.

Both are paid per second of video, so clips are only made when you switch them on for an edit, at most
STUDIO_AI_VIDEO_MAX clips (default 2) of STUDIO_AI_VIDEO_SECONDS each (default 4). Generation takes minutes per clip.
Keys stay in the server's environment. Failures are logged and the edit carries on without the clip.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..config import DATA_DIR
from . import visuals

CACHE = DATA_DIR / "cache" / "ai-videos"
VEO_MODEL = os.environ.get("GEMINI_VIDEO_MODEL", "veo-3.0-fast-generate-001")
SORA_MODEL = os.environ.get("OPENAI_VIDEO_MODEL", "sora-2")
MAX_CLIPS = int(os.environ.get("STUDIO_AI_VIDEO_MAX", "2"))
SECONDS = int(os.environ.get("STUDIO_AI_VIDEO_SECONDS", "4"))
POLL_LIMIT = float(os.environ.get("STUDIO_AI_VIDEO_WAIT", "600"))   # seconds to wait for one clip
POLL_EVERY = 8.0
GEMINI = "https://generativelanguage.googleapis.com/v1beta"


def provider() -> str:
    want = os.environ.get("STUDIO_AI_VIDEO", "auto").strip().lower()
    if want in ("off", "none", "0", "false"):
        return "off"
    if want == "veo":
        return "veo" if os.environ.get("GEMINI_API_KEY") else "off"
    if want == "sora":
        return "sora" if os.environ.get("OPENAI_API_KEY") else "off"
    if os.environ.get("GEMINI_API_KEY"):
        return "veo"
    if os.environ.get("OPENAI_API_KEY"):
        return "sora"
    return "off"


def status() -> dict:
    p = provider()
    notes = {"off": "AI video clips need GEMINI_API_KEY (Google Veo) or OPENAI_API_KEY (Sora).",
             "veo": f"Google Veo ({VEO_MODEL}): billed per second to your Google AI account; up to {MAX_CLIPS} clips of {SECONDS} s.",
             "sora": f"OpenAI Sora ({SORA_MODEL}): billed per second to your OpenAI account; up to {MAX_CLIPS} clips of {SECONDS} s."}
    return {"provider": p, "note": notes[p], "maxClips": MAX_CLIPS, "seconds": SECONDS}


def _http(url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "reel-studio", **(headers or {})},
                                 method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def _veo(prompt: str, aspect: str, seconds: int, progress) -> bytes:
    key = {"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")}
    params = {"aspectRatio": "9:16" if aspect == "9:16" else "16:9", "durationSeconds": seconds}
    body = {"instances": [{"prompt": prompt}], "parameters": params}
    try:
        raw, _ = _http(f"{GEMINI}/models/{VEO_MODEL}:predictLongRunning", json.dumps(body).encode(),
                       {"Content-Type": "application/json", **key})
    except urllib.error.HTTPError as e:   # some models take no duration: ask again without it
        if e.code != 400:
            raise
        body["parameters"] = {"aspectRatio": params["aspectRatio"]}
        raw, _ = _http(f"{GEMINI}/models/{VEO_MODEL}:predictLongRunning", json.dumps(body).encode(),
                       {"Content-Type": "application/json", **key})
    op = json.loads(raw)["name"]
    t0 = time.time()
    while True:
        j = json.loads(_http(f"{GEMINI}/{op}", headers=key)[0])
        if j.get("done"):
            break
        if time.time() - t0 > POLL_LIMIT:
            raise RuntimeError("Veo took too long")
        progress(min(0.95, (time.time() - t0) / 120))
        time.sleep(POLL_EVERY)
    if j.get("error"):
        raise RuntimeError(f"Veo: {j['error'].get('message', j['error'])}")
    samples = ((j.get("response") or {}).get("generateVideoResponse") or {}).get("generatedSamples") or []
    uri = samples and (samples[0].get("video") or {}).get("uri")
    if not uri:
        raise RuntimeError("Veo returned no video (it may have been filtered)")
    return _http(uri, headers=key, timeout=300)[0]


def _sora(prompt: str, aspect: str, seconds: int, progress) -> bytes:
    auth = {"Authorization": f"Bearer {os.environ.get('OPENAI_API_KEY', '')}"}
    size = "720x1280" if aspect == "9:16" else "1280x720"
    secs = str(min((4, 8, 12), key=lambda s: abs(s - seconds)))
    raw, _ = _http("https://api.openai.com/v1/videos", json.dumps({"model": SORA_MODEL, "prompt": prompt, "seconds": secs,
                                                                   "size": size}).encode(),
                   {"Content-Type": "application/json", **auth})
    vid = json.loads(raw)["id"]
    t0 = time.time()
    while True:
        j = json.loads(_http(f"https://api.openai.com/v1/videos/{vid}", headers=auth)[0])
        st = j.get("status")
        if st == "completed":
            break
        if st == "failed":
            raise RuntimeError(f"Sora: {(j.get('error') or {}).get('message', 'failed')}")
        if time.time() - t0 > POLL_LIMIT:
            raise RuntimeError("Sora took too long")
        progress(min(0.95, float(j.get("progress") or 0) / 100 or (time.time() - t0) / 120))
        time.sleep(POLL_EVERY)
    return _http(f"https://api.openai.com/v1/videos/{vid}/content", headers=auth, timeout=300)[0]


PROVIDERS = {"veo": _veo, "sora": _sora}


def generate(prompt: str, aspect: str = "9:16", seconds: int | None = None, which: str | None = None,
             progress=lambda f: None) -> Path:
    which = which or provider()
    if which == "off":
        raise RuntimeError("AI video is off (no key)")
    seconds = int(seconds or SECONDS)
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(json.dumps([which, VEO_MODEL, SORA_MODEL, prompt, aspect, seconds]).encode()).hexdigest()[:20]
    out = CACHE / f"{key}.mp4"
    if out.is_file() and out.stat().st_size > 1000:
        return out
    try:
        data = PROVIDERS[which](prompt, aspect, seconds, progress)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{which}: HTTP {e.code} {e.read()[:200].decode('utf8', 'replace').strip()}") from None
    out.write_bytes(data)
    return out


def clip_prompt(sentence: str, style: str, look: str | None = None) -> str:
    base = visuals.scene_prompt(sentence, style, look).replace("The picture shows", "The video shows")
    return base + " Smooth, slow camera movement, 9:16 vertical framing, no people speaking, no on-screen text."
