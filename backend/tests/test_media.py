"""Media pipeline tests on generated footage: ingest, silence removal, transcription,
analysis (tilt/face/reframe), ops, ASS rendering, exports, audio chain, chroma key, bakes."""
from __future__ import annotations

import copy
import json
import subprocess

import numpy as np
import pytest

from app import ffutil, jobs, storage
from app.assistant.ops import run_ops
from app.audio.enhance import PRESETS as VOICE_PRESETS
from app.audio.silence import detect_silences
from app.captions.ass import CAPTION_PRESETS
from app.config import FFMPEG, rnnoise_available
from app.render import export as ex
from app.render.graph import TRANSITIONS, derived_key
from app.render.timeline import layout, map_words, total_duration
from app.schema import make_item
from app.vision.analyze import analyze_faces, suggest_tilt


def ops(project, *oplist):
    r = jobs.run_inline(run_ops, project["id"], project, [o if isinstance(o, dict) else {"op": o} for o in oplist])
    p = r["project"]
    p["assets"] = storage.load_assets(project["id"])
    return p, r["log"]


def frame_rgb(jpg: bytes) -> np.ndarray:
    import cv2
    return cv2.cvtColor(cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def lufs(path) -> float:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    line = [ln for ln in r.stderr.splitlines() if ln.strip().startswith("I:")][-1]
    return float(line.split()[1])


# ---------------------------------------------------------------- ingest

def test_ingest_outputs(talk_project):
    a = talk_project["assets"]["talk"]
    assert a["status"] == "ready" and a["kind"] == "video" and a["width"] == 1280 and a["hasAudio"]
    d = storage.media_dir(talk_project["pid"], a["id"])
    for f in ("proxy.mp4", "thumbs.jpg", "thumbs.json", "thumb.jpg", "waveform.json"):
        assert (d / f).is_file(), f
    w = json.loads((d / "waveform.json").read_text())
    assert w["rate"] == 50 and abs(len(w["peaks"]) / 50 - a["duration"]) < 0.5
    assert talk_project["assets"]["music"]["kind"] == "audio"


def test_ingest_rejects_garbage(talk_project, tmp_path):
    from app.media.ingest import ingest
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(Exception):
        jobs.run_inline(ingest, talk_project["pid"], "m_bad", str(bad))
    assert storage.load_assets(talk_project["pid"])["m_bad"]["status"] == "error"
    storage.remove_asset(talk_project["pid"], "m_bad")


# ---------------------------------------------------------------- silence

def test_detect_silences_finds_pauses(media):
    r = detect_silences(str(media["talk"]))
    long = [s for s in r["silences"] if s[1] - s[0] > 1.2]
    assert len(long) >= 2  # the two 1.6 s pauses between sentences


def test_remove_silences_shortens_and_keeps_sync(project):
    before = total_duration(project)
    p, log = ops(project, "remove_silences")
    after = total_duration(p)
    assert before - after > 2.5 and len(p["tracks"]["main"]["clips"]) >= 3
    assert all(c["out"] > c["in"] for c in p["tracks"]["main"]["clips"])


# ---------------------------------------------------------------- captions

@pytest.fixture(scope="module")
def captioned(talk_project):
    p = storage.full_project(talk_project["pid"])
    p, log = ops(p, "remove_silences", {"op": "add_captions", "args": {"language": "en", "style": "creator"}})
    return p


def test_whisper_transcribes_with_word_timing(captioned):
    words = captioned["captions"]["words"]
    text = " ".join(w["text"].lower() for w in words)
    for expected in ("instagram", "captions", "tips"):
        assert expected in text, text
    assert all(w["end"] > w["start"] for w in words)
    assert any(w["hl"] for w in words)  # keywords highlighted
    # words still land on the timeline after cutting pauses
    assert len(map_words(captioned)) >= len(words) * 0.9


@pytest.mark.parametrize("preset", list(CAPTION_PRESETS))
def test_every_caption_preset_renders(captioned, preset):
    p = copy.deepcopy(captioned)
    p, _ = ops(p, {"op": "set_caption_style", "args": {"style": preset}})
    p2 = copy.deepcopy(p)
    p2["captions"]["enabled"] = False
    diff = 0.0
    # word 4, and a long word for the one-word presets (a short word like "a" is only a few pixels)
    for w in (map_words(p)[3], max(map_words(p)[:10], key=lambda x: len(x["text"]))):
        a = frame_rgb(ex.render_frame(p["id"], p, (w["start"] + w["end"]) / 2, 360))
        b = frame_rgb(ex.render_frame(p["id"], p2, (w["start"] + w["end"]) / 2, 360))
        diff = max(diff, np.abs(a.astype(int) - b.astype(int)).mean())
    assert diff > 0.3, "caption pixels expected"


def test_text_stickers_and_face_keywords_render(captioned):
    p = copy.deepcopy(captioned)
    p, log = ops(p, "keywords_above_head", "zoom_on_keywords")
    kws = [t for t in p["tracks"]["text"]["items"] if t["anchor"] == "face"]
    assert kws, log
    p["tracks"]["text"]["items"] += [make_item("text", type=t, text="HELLO", subtext="sub", start=0.2, duration=2)
                                     for t in ("title", "lowerThird", "popup", "callout", "plain")]
    p["tracks"]["stickers"]["items"] += [make_item("stickers", shape=s, start=0.2, duration=2, x=0.2 + i * 0.05)
                                         for i, s in enumerate(("arrow", "star", "heart", "check", "bell"))]
    jpg = ex.render_frame(p["id"], p, 1.0, 360)
    assert len(jpg) > 5000


def test_telugu_captions_render(captioned):
    p = copy.deepcopy(captioned)
    tel = ["నమస్కారం", "అందరికీ", "ఈరోజు", "చూపిస్తాను"]
    for w, t in zip(p["captions"]["words"], tel * 20):
        w["text"] = t
    p["captions"]["style"]["font"] = "Anton"
    w = map_words(p)[1]
    assert frame_rgb(ex.render_frame(p["id"], p, (w["start"] + w["end"]) / 2, 360)).std() > 10


# ---------------------------------------------------------------- vision

def test_tilt_and_face_analysis(media):
    a = ffutil.probe(media["talk"])
    faces = analyze_faces(str(media["talk"]), a["duration"])
    assert faces["median"] and faces["coverage"] > 0.8
    assert 0.6 < faces["median"]["cx"] < 0.85  # face placed right of centre
    tilt = suggest_tilt(faces, str(media["talk"]), a["duration"])
    assert -5.0 < tilt["angle"] < -3.0  # footage was rotated by 4°


def test_straighten_reframe_enhance_ops(project):
    p, log = ops(project, "straighten", "reframe", "auto_enhance", {"op": "set_look", "args": {"look": "dslr"}})
    c = p["tracks"]["main"]["clips"][0]
    assert -5 < c["enhance"]["tilt"] < -3
    assert 0.6 < c["enhance"]["reframe"]["cx"] < 0.85
    assert c["color"]["auto"] and c["color"]["look"] == "dslr"
    jpg = ex.render_frame(p["id"], p, 2.0, 360)
    # the face (skin tones) should now be near the horizontal centre of the 9:16 frame
    rgb = frame_rgb(jpg).astype(int)
    skin = (rgb[..., 0] > 120) & (rgb[..., 0] > rgb[..., 1] + 15) & (rgb[..., 1] > rgb[..., 2])
    ys, xs = np.nonzero(skin)
    assert abs(np.median(xs) / rgb.shape[1] - 0.5) < 0.2


def test_chroma_key(talk_project):
    pid = talk_project["pid"]
    p = storage.full_project(pid)
    g = talk_project["assets"]["green"]
    c = copy.deepcopy(p["tracks"]["main"]["clips"][0])
    c.update(id="c_green", assetId=g["id"], **{"in": 0, "out": 2})
    c["background"].update(mode="chroma", color="#2040ff")
    p["tracks"]["main"]["clips"] = [c]
    rgb = frame_rgb(ex.render_frame(pid, p, 0.5, 270)).astype(int)
    green = (rgb[..., 1] > 150) & (rgb[..., 0] < 100) & (rgb[..., 2] < 100)
    blue = (rgb[..., 2] > 150) & (rgb[..., 0] < 100)
    assert green.mean() < 0.02 and blue.mean() > 0.3


@pytest.mark.parametrize("mode", ["blur", "dim"])
def test_background_segmentation_bake(talk_project, mode):
    from app.vision.bake import ensure_derived
    pid = talk_project["pid"]
    p = storage.full_project(pid)
    c = p["tracks"]["main"]["clips"][0]
    c["out"] = 2.0
    c["background"].update(mode=mode, blur=20)
    jobs.run_inline(ensure_derived, pid, p, storage.cache_dir(pid), (0, 1))
    key = derived_key(c)
    out = storage.cache_dir(pid) / "derived" / f"{key}.mp4"
    assert out.is_file() and (out.parent / f"{key}_proxy.mp4").is_file()
    info = ffutil.probe(out)
    assert info["width"] == 1280 and info["hasAudio"]


def test_stabilize_bake(talk_project):
    from app.vision.bake import ensure_derived
    pid = talk_project["pid"]
    p = storage.full_project(pid)
    c = p["tracks"]["main"]["clips"][0]
    c["enhance"]["stabilize"] = 5
    jobs.run_inline(ensure_derived, pid, p, storage.cache_dir(pid), (0, 1))
    assert (storage.cache_dir(pid) / "derived" / f"{derived_key(c)}.mp4").is_file()


# ---------------------------------------------------------------- audio

@pytest.mark.parametrize("preset", list(VOICE_PRESETS))
def test_voice_presets_render(project, preset):
    p = copy.deepcopy(project)
    p["audio"]["voice"].update(VOICE_PRESETS[preset])
    p["tracks"]["main"]["clips"][0]["out"] = 4
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": "reel", "resolution": "720p", "quality": "draft"})
    assert ffutil.probe(storage.exports_dir(p["id"]) / res["file"])["hasAudio"]


def test_rnnoise_used_when_installed():
    from app.audio.enhance import voice_filters
    chain = ",".join(voice_filters({"denoise": "ai", "eq": [0] * 5}))
    assert ("arnndn" in chain) == rnnoise_available()


def test_loudness_normalised_and_music_ducked(project):
    p = copy.deepcopy(project)
    m = storage.load_assets(p["id"])["m_music"]
    p["tracks"]["audio"]["clips"] = [make_item("audio", assetId=m["id"], **{"in": 0, "out": 15}, volume=0.4)]
    p["audio"]["normalize"]["target"] = -14.0
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": "reel", "resolution": "720p", "quality": "draft"})
    out = storage.exports_dir(p["id"]) / res["file"]
    assert abs(lufs(out) - (-14.0)) < 1.5


# ---------------------------------------------------------------- export

@pytest.mark.parametrize("preset,size,fps", [("reel", (1080, 1920), 30), ("shorts", (1080, 1920), 60),
                                             ("youtube", (1920, 1080), 30), ("square", (1080, 1080), 30)])
def test_export_presets(project, preset, size, fps):
    p = copy.deepcopy(project)
    p["tracks"]["main"]["clips"][0]["out"] = 2.5
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": preset, "resolution": "1080p", "quality": "draft"})
    info = ffutil.probe(storage.exports_dir(p["id"]) / res["file"])
    assert (info["width"], info["height"]) == size and round(info["fps"]) == fps
    assert abs(info["duration"] - 2.5) < 0.15


def test_export_720p_and_4k_guard(project):
    assert ex.resolve_options(project, {"preset": "reel", "resolution": "720p"})["W"] == 720
    with pytest.raises(ValueError):
        ex.resolve_options(project, {"preset": "reel", "resolution": "4k"})  # 720p source


@pytest.mark.parametrize("trans", ["fade", "slideleft", "circleopen", "zoomin"])
def test_transitions_speed_overlay_effects_export(project, trans):
    p = copy.deepcopy(project)
    base = p["tracks"]["main"]["clips"][0]
    a, b = copy.deepcopy(base), copy.deepcopy(base)
    a.update(id="c_a", **{"in": 0, "out": 3})
    b.update(id="c_b", **{"in": 8, "out": 12}, speed=2.0, transition={"type": trans, "duration": 0.5})
    p["tracks"]["main"]["clips"] = [a, b]
    ov = copy.deepcopy(base)
    ov.update(id="o_1", start=0.5, **{"in": 1, "out": 2.5})
    ov["transform"].update(fit="custom", scale=0.4, x=0.2, y=-0.2)
    p["tracks"]["overlay"]["clips"] = [ov]
    p["tracks"]["effects"]["items"] = [make_item("effects", type="punchIn", start=1, duration=0.6),
                                       make_item("effects", type="shake", start=3.2, duration=0.4),
                                       make_item("effects", type="flash", start=2.4, duration=0.3)]
    p["settings"].update(fadeIn=0.3, fadeOut=0.3)
    expected = total_duration(p)
    assert expected == pytest.approx(3 + 2 - 0.5)
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": "reel", "resolution": "720p", "quality": "draft"})
    info = ffutil.probe(storage.exports_dir(p["id"]) / res["file"])
    assert abs(info["duration"] - expected) < 0.15


def test_all_transitions_compile(project):
    from app.render.graph import compile_project
    p = copy.deepcopy(project)
    base = p["tracks"]["main"]["clips"][0]
    clips = []
    for i, t in enumerate(TRANSITIONS):
        c = copy.deepcopy(base)
        c.update(id=f"c{i}", **{"in": i * 0.5, "out": i * 0.5 + 1}, transition={"type": t, "duration": 0.3})
        clips.append(c)
    p["tracks"]["main"]["clips"] = clips
    g = compile_project(p, 270, 480, 30, storage.cache_dir(p["id"]), base_size=(1080, 1920), want_audio=False)
    args = g.args() + ["-map", f"[{g.vout}]", "-f", "null", "-"]
    r = subprocess.run([FFMPEG, "-hide_banner", "-v", "error", "-nostdin", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


def test_professional_reel_pipeline(talk_project):
    p = storage.full_project(talk_project["pid"])
    p, log = ops(p, "professional_reel")
    assert p["settings"]["aspect"] == "9:16"
    assert len(p["tracks"]["main"]["clips"]) >= 3 and p["captions"]["words"]
    assert p["audio"]["voice"]["denoise"] != "off"
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": "reel", "resolution": "1080p", "quality": "draft"})
    info = ffutil.probe(storage.exports_dir(p["id"]) / res["file"])
    assert (info["width"], info["height"]) == (1080, 1920) and abs(info["duration"] - total_duration(p)) < 0.2


@pytest.mark.parametrize("a_in,a_out,loop", [("rise", "slide", "shine"), ("wipe", "fall", "glow"), ("cascade", "glitch", "blink"),
                                             ("drawon", "zoompast", "rotate"), ("flip", "dissolve", "ticker"),
                                             ("spin", "shrink", "shake"), ("blur", "fade", "pulse"), ("zoom", "slide", "none")])
def test_reel_library_text_animations(captioned, a_in, a_out, loop):
    """The entrance / exit / loop animations of the reel animation library, on a title."""
    from app.captions import ass
    from app.schema import make_item
    p = copy.deepcopy(captioned)
    p["captions"]["enabled"] = False
    p["tracks"]["text"]["items"] = [make_item("text", start=0.5, duration=3.0, text="SQL JOINS", animIn=a_in, animOut=a_out,
                                             emphasis=loop, easing="spring", animDuration=0.6)]
    doc = ass.build_ass(p, 1080, 1920) if "build_ass" in dir(ass) else None
    frames = [frame_rgb(ex.render_frame(p["id"], p, t, 270)) for t in (0.6, 2.0, 3.45)]
    q = copy.deepcopy(p)
    q["tracks"]["text"]["items"] = []
    base = frame_rgb(ex.render_frame(p["id"], q, 2.0, 270))
    assert np.abs(frames[1].astype(int) - base.astype(int)).mean() > 0.05, "title visible mid-way"
    assert np.abs(frames[0].astype(int) - frames[1].astype(int)).mean() > 0.01, "entrance animates"
