"""Auto Reel: video + optional voice recording / script / instruction → captions and suitable animations."""
from __future__ import annotations

import io
import shutil

import numpy as np
import pytest
from PIL import Image

from app import jobs, storage
from app.assistant.auto_reel import plan_animations
from app.assistant.ops import run_ops
from app.render import export as ex
from app.render.fxbake import plan_for
from app.render.timeline import map_words, total_duration


def words(text: str, step: float = 0.35, hl: set[str] = frozenset()):
    return [{"text": w, "start": 0.5 + i * step, "end": 0.5 + i * step + 0.3, "hl": w.strip(",.").lower() in hl}
            for i, w in enumerate(text.split())]


SPEECH = ("Hello everyone, here are my growth secrets. First, post consistently every day. Second, use captions "
          "on every video. Third, reply to comments. That is the whole plan, it is really simple and it works. "
          "With it I grew to 10K followers in one year, it was slow at the start but it worked. "
          "Keep it honest and real with your people. Don't buy followers ever. That is all for today, my friends, see you soon. "
          "Follow me for more and comment YES below")


def test_plan_picks_effects_for_what_is_said():
    w = words(SPEECH, hl={"secrets", "captions"})
    total = w[-1]["end"] + 1.0
    fx = plan_animations(w, total, "lots")
    names = [f["fx"] for f in fx]
    assert "todo" in names and "liquid-glass-graph" in names and "reject-stamp" in names
    todo = next(f for f in fx if f["fx"] == "todo")
    assert todo["text"].split("|")[0].lower().startswith("post consistently")
    ticks = [float(t) for t in todo["opts"]["ticks"].split("|")]
    assert len(ticks) == 3 and ticks == sorted(ticks)
    graph = next(f for f in fx if f["fx"] == "liquid-glass-graph")
    assert graph["opts"]["to"] == "10K"
    # never overlapping, inside the video
    spans = sorted((f["start"], f["start"] + f["duration"]) for f in fx)
    assert all(b <= c for (_, b), (c, _) in zip(spans, spans[1:]))
    assert all(0 < a and b < total for a, b in spans)


def test_amount_controls_density():
    w = words(SPEECH, hl={"secrets", "captions", "followers", "reach"})
    total = w[-1]["end"] + 1.0
    n = {a: len(plan_animations(w, total, a)) for a in ("none", "few", "some", "lots")}
    assert n["none"] == 0 and 1 <= n["few"] <= n["some"] <= n["lots"]


def test_tick_times_follow_the_bake_window():
    plan = plan_for([{"fx": "todo", "start": 10.0, "duration": 5.0, "text": "a|b", "opts": {"ticks": "11.0|13.5"}},
                     {"fx": "tap", "start": 20.0, "duration": 2.0, "opts": {"at": 20.8}}], 9.0)
    assert plan[0]["ticks"] == "2.000|4.500" and plan[1]["at"] == pytest.approx(11.8)


@pytest.fixture(scope="module")
def auto_project(media):
    from app.media.ingest import ingest
    p = storage.create_project("auto", "16:9")
    pid = p["id"]
    for name in ("green", "speech"):
        aid = f"m_{name}"
        d = storage.media_dir(pid, aid)
        dst = d / f"source{media[name].suffix}"
        shutil.copy(media[name], dst)
        storage.update_asset(pid, aid, id=aid, name=media[name].name, path=str(dst))
        jobs.run_inline(ingest, pid, aid, str(dst))
    r = jobs.run_inline(run_ops, pid, storage.full_project(pid), [{"op": "auto_reel", "args": {
        "video": "m_green", "audio": "m_speech", "amount": "lots",
        "prompt": "make it energetic with neon captions"}}])
    storage.save_project(r["project"])
    return storage.full_project(pid), r["log"]


def test_voice_recording_becomes_the_reel_sound_and_captions(auto_project):
    p, log = auto_project
    clip = p["tracks"]["main"]["clips"][0]
    a = p["assets"][clip["assetId"]]
    assert a.get("voiceover") == {"video": "m_green", "audio": "m_speech"} and a["hasAudio"]
    assert p["settings"]["aspect"] == "9:16" and p["captions"]["enabled"]
    text = " ".join(w["text"].lower() for w in map_words(p))
    assert "instagram" in text and "captions" in text, log
    assert p["captions"]["style"]["preset"] == "neon", log  # from the instruction
    assert p["audio"]["normalize"]["target"] == -14


def test_animations_are_added_and_render(auto_project):
    p, log = auto_project
    fx = [x for x in p["tracks"]["fx"]["items"] if x.get("auto") == "auto_reel"]
    assert fx, log
    assert {x["fx"] for x in fx} & {"todo", "backdrop-word", "spotlight", "lean-in"}, fx
    assert any("Animations:" in m for m in log)
    x = fx[0]
    t = x["start"] + x["duration"] * 0.6
    on = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, t, 360))).convert("RGB")).astype(int)
    q = {**p, "tracks": {**p["tracks"], "fx": {**p["tracks"]["fx"], "items": []}}}
    off = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], q, t, 360))).convert("RGB")).astype(int)
    assert np.abs(on - off).mean() > 1.0
    assert total_duration(p) > 5


def test_needs_a_video():
    p = storage.create_project("empty", "9:16")
    with pytest.raises(ValueError, match="video"):
        jobs.run_inline(run_ops, p["id"], storage.full_project(p["id"]), [{"op": "auto_reel"}])
