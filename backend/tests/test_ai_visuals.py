"""Online AI pictures: provider choice, response parsing, caching, graceful failure, and placement in the edit.
The network is replaced by fakes here; nothing leaves the machine."""
from __future__ import annotations

import base64
import io
import json

import numpy as np
import pytest
from PIL import Image

from app import jobs, storage
from app.ai import visuals as av
from app.assistant.ops import run_ops
from app.render import export as ex


def png(color=(200, 60, 140), size=(256, 448)) -> bytes:
    b = io.BytesIO()
    im = Image.new("RGB", size, color)
    for k in range(0, size[0], 32):
        im.paste((40, 200, 220), (k, 0, k + 8, size[1]))
    im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "STUDIO_AI_IMAGES"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(av, "CACHE", tmp_path / "ai")
    monkeypatch.setattr(av, "FREE_GAP", 0.0)


def test_provider_choice(monkeypatch):
    assert av.provider() == "pollinations"
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert av.provider() == "openai"
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    assert av.provider() == "gemini"
    monkeypatch.setenv("STUDIO_AI_IMAGES", "off")
    assert av.provider() == "off" and "off" in av.status()["note"]


def test_gemini_and_openai_responses_are_parsed(monkeypatch):
    seen = {}

    def fake(url, data=None, headers=None, timeout=None):
        seen[url.split("/")[2]] = (json.loads(data), headers)
        if "googleapis" in url:
            return json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}, {"inlineData": {
                "mimeType": "image/png", "data": base64.b64encode(png()).decode()}}]}}]}).encode(), "application/json"
        return json.dumps({"data": [{"b64_json": base64.b64encode(png()).decode()}]}).encode(), "application/json"
    monkeypatch.setattr(av, "_http", fake)
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("OPENAI_API_KEY", "o-key")
    assert Image.open(av.generate("a database", "9:16", "gemini")).size == (256, 448)
    assert Image.open(av.generate("a database", "9:16", "openai")).size == (256, 448)
    body, h = seen["generativelanguage.googleapis.com"]
    assert h["x-goog-api-key"] == "g-key" and body["generationConfig"]["imageConfig"]["aspectRatio"] == "9:16"
    body, h = seen["api.openai.com"]
    assert h["Authorization"] == "Bearer o-key" and body["size"] == "1024x1536"


def test_cache_and_failure(monkeypatch):
    calls = []

    def ok(prompt, aspect):
        calls.append(prompt)
        return png()
    monkeypatch.setitem(av.PROVIDERS, "pollinations", ok)
    a = av.generate("same prompt")
    b = av.generate("same prompt")
    assert a == b and len(calls) == 1              # cached: a re-edit does not pay twice

    def down(prompt, aspect):
        raise OSError("network is unreachable")
    monkeypatch.setitem(av.PROVIDERS, "pollinations", down)
    monkeypatch.setattr(av.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="unreachable"):
        av.generate("another prompt")


def test_prompts_ask_for_no_text_and_follow_the_style():
    pr = av.scene_prompt("An inner join keeps the rows that match", "sql")
    assert "database" in pr and "No text" in pr and "inner join" in pr
    ws = [{"text": t, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, t in
          enumerate("Today we learn joins. An inner join keeps rows that match. Bye".split())]
    ss = av.sentences(ws, min_words=3)
    assert [s["text"] for s in ss] == ["Today we learn joins.", "An inner join keeps rows that match."]


def test_text_video_gets_full_screen_pictures(monkeypatch):
    monkeypatch.setitem(av.PROVIDERS, "pollinations", lambda prompt, aspect: png())
    p = storage.create_project("ai text", "9:16")
    text = "SQL joins in one minute.\nAn inner join keeps the rows that match.\nA left join keeps every row from the left table."
    r = jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {"prompt": text}}])
    q, log = r["project"], r["log"]
    pics = [x for x in q["tracks"]["fx"]["items"] if x["fx"] == "ai-image"]
    assert len(pics) == 3 and all(x["opts"]["full"] == "1" for x in pics), log
    assert any("Online AI pictures: 3" in m for m in log)
    q["assets"] = storage.load_assets(p["id"])
    assert sum(1 for a in q["assets"].values() if a.get("generated") == "ai-image" and a["status"] == "ready") == 3
    t = pics[1]["start"] + 0.8
    on = np.asarray(Image.open(io.BytesIO(ex.render_frame(q["id"], q, t, 360))).convert("RGB")).astype(int)
    off_q = {**q, "tracks": {**q["tracks"], "fx": {**q["tracks"]["fx"], "items": [x for x in q["tracks"]["fx"]["items"] if x["fx"] != "ai-image"]}}}
    off = np.asarray(Image.open(io.BytesIO(ex.render_frame(q["id"], off_q, t, 360))).convert("RGB")).astype(int)
    assert np.abs(on - off).mean() > 8                                 # the picture is on screen


def test_offline_edit_still_finishes(monkeypatch):
    def down(prompt, aspect):
        raise OSError("[Errno 101] Network is unreachable")
    monkeypatch.setitem(av.PROVIDERS, "pollinations", down)
    monkeypatch.setattr(av.time, "sleep", lambda s: None)
    p = storage.create_project("offline", "9:16")
    text = "Meta ads basics.\nEvery ad has a campaign.\nThen an ad set and an ad."
    r = jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {"prompt": text}}])
    assert not [x for x in r["project"]["tracks"]["fx"]["items"] if x["fx"] == "ai-image"]
    assert any("Online pictures skipped" in m and "unreachable" in m for m in r["log"])
    assert any("ready" in m for m in r["log"])


# ---------------------------------------------------------------- AI video clips (Veo / Sora), faked

from app.ai import videos as avid  # noqa: E402


def test_video_provider_needs_a_key(monkeypatch):
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "STUDIO_AI_VIDEO"):
        monkeypatch.delenv(k, raising=False)
    assert avid.provider() == "off" and "GEMINI_API_KEY" in avid.status()["note"]
    monkeypatch.setenv("OPENAI_API_KEY", "o")
    assert avid.provider() == "sora"
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert avid.provider() == "veo"


def test_veo_and_sora_flows(monkeypatch, tmp_path, media):
    monkeypatch.setattr(avid, "CACHE", tmp_path / "v")
    monkeypatch.setattr(avid, "POLL_EVERY", 0.0)
    clip = media["green"].read_bytes()
    calls = []

    def fake(url, data=None, headers=None, timeout=None):
        calls.append((url, json.loads(data) if data else None, headers))
        if url.endswith(":predictLongRunning"):
            return json.dumps({"name": "models/veo/operations/op1"}).encode(), "application/json"
        if url.endswith("/operations/op1"):
            n = sum(1 for c in calls if c[0].endswith("op1"))
            return json.dumps({"done": n > 1, "response": {"generateVideoResponse": {"generatedSamples": [
                {"video": {"uri": "https://generativelanguage.googleapis.com/v1beta/files/f1:download?alt=media"}}]}}}).encode(), "j"
        if "files/f1" in url or url.endswith("/content"):
            return clip, "video/mp4"
        if url.endswith("/v1/videos"):
            return json.dumps({"id": "video_1", "status": "queued"}).encode(), "j"
        if url.endswith("/v1/videos/video_1"):
            n = sum(1 for c in calls if c[0].endswith("video_1"))
            return json.dumps({"id": "video_1", "status": "completed" if n > 1 else "in_progress", "progress": 50}).encode(), "j"
        raise AssertionError(url)
    monkeypatch.setattr(avid, "_http", fake)
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("OPENAI_API_KEY", "o-key")
    a = avid.generate("tables joining", "9:16", 4, "veo")
    b = avid.generate("tables joining", "9:16", 4, "sora")
    assert a.read_bytes() == clip and b.read_bytes() == clip
    veo_req = next(c for c in calls if c[0].endswith(":predictLongRunning"))
    assert veo_req[1]["parameters"]["aspectRatio"] == "9:16" and veo_req[2]["x-goog-api-key"] == "g-key"
    sora_req = next(c for c in calls if c[0].endswith("/v1/videos"))
    assert sora_req[1]["size"] == "720x1280" and sora_req[1]["seconds"] == "4" and "o-key" in sora_req[2]["Authorization"]


def test_video_clips_are_placed_and_capped(monkeypatch, media):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setattr(avid, "MAX_CLIPS", 2)
    monkeypatch.setattr(avid, "generate", lambda prompt, aspect, seconds=None, which=None, progress=None: media["green"])
    monkeypatch.setitem(av.PROVIDERS, "pollinations", lambda prompt, aspect: png())
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("STUDIO_AI_VIDEO", "auto")
    monkeypatch.setenv("OPENAI_API_KEY", "o")        # video: sora; pictures: openai would be chosen, so force free
    monkeypatch.setenv("STUDIO_AI_IMAGES", "pollinations")
    p = storage.create_project("ai video", "9:16")
    text = ("SQL joins in one minute.\nAn inner join keeps the rows that match in both tables.\n"
            "A left join keeps every row from the left table.\nA full join keeps everything from both sides.")
    r = jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {"prompt": text, "ai_video": "auto"}}])
    q, log = r["project"], r["log"]
    vids = [c for c in q["tracks"]["overlay"]["clips"] if c.get("auto") == "auto_reel_video"]
    assert len(vids) == 2 and all(c["muted"] and c["transform"]["fit"] == "fill" for c in vids), log
    pics = [x for x in q["tracks"]["fx"]["items"] if x["fx"] == "ai-image"]
    assert not any(v["start"] < x["start"] + x["duration"] and x["start"] < v["start"] + v["out"] for v in vids for x in pics)
    q["assets"] = storage.load_assets(p["id"])
    v = vids[0]
    on = np.asarray(Image.open(io.BytesIO(ex.render_frame(q["id"], q, v["start"] + 1.0, 360))).convert("RGB")).astype(int)
    assert on[..., 1].mean() > on[..., 0].mean() + 30                     # the (green) clip fills the frame


def test_no_key_means_no_video_and_a_hint(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(av.PROVIDERS, "pollinations", lambda prompt, aspect: png())
    p = storage.create_project("no key", "9:16")
    r = jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel", "args": {
        "prompt": "Meta ads basics.\nEvery ad has a campaign.\nThen an ad set and an ad.", "ai_video": "auto"}}])
    assert not r["project"]["tracks"]["overlay"]["clips"]
    assert any("AI video clips: off" in m for m in r["log"])
