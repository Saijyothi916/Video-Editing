"""Pure-logic tests: schema, timeline layout, word mapping, geometry, planner, keywords, LUTs."""
from __future__ import annotations

import numpy as np
import pytest

from app.assistant.planner import local_plan, plan
from app.captions.ass import CAPTION_PRESETS, chunk_words
from app.captions.fonts import font_for, is_telugu, text_width
from app.captions.keywords import pick_keywords, score_words
from app.render.geometry import clip_geometry
from app.render.timeline import active_clip, layout, map_words, slice_project, total_duration
from app.schema import ASPECTS, make_clip, make_item, new_project, normalize_project
from app.vision.luts import LOOKS, apply_look, write_cube

ASSET = {"id": "a1", "duration": 10.0, "width": 1920, "height": 1080, "path": "x.mp4"}


def proj(*clips):
    p = new_project("t", "9:16")
    p["tracks"]["main"]["clips"] = [make_clip(ASSET, **c) for c in clips]
    return normalize_project(p)


# ---------------------------------------------------------------- schema

def test_new_project_defaults():
    p = new_project("x", "16:9")
    assert (p["settings"]["width"], p["settings"]["height"]) == ASPECTS["16:9"]
    assert set(p["tracks"]) == {"main", "overlay", "audio", "text", "stickers", "effects", "fx"}
    assert p["captions"]["style"]["preset"] == "creator"
    assert p["audio"]["normalize"]["target"] == -14.0


def test_normalize_fills_partial_and_keeps_unknown():
    p = normalize_project({"settings": {"aspect": "1:1", "fps": 59.94}, "tracks": {"main": {"clips": [{"assetId": "a", "in": 0, "out": 2, "custom": 1}]}}})
    c = p["tracks"]["main"]["clips"][0]
    assert c["id"] and c["speed"] == 1.0 and c["color"]["look"] == "none" and c["custom"] == 1
    assert p["settings"]["fps"] == 60 and p["settings"]["width"] == 1080 and p["settings"]["height"] == 1080
    assert make_item("text", text="Hi")["text"] == "Hi"


# ---------------------------------------------------------------- timeline

def test_layout_transitions_overlap_like_xfade():
    p = proj({"in": 0, "out": 4}, {"in": 5, "out": 9, "transition": {"type": "fade", "duration": 0.5}})
    pl = layout(p)
    assert pl[1].start == pytest.approx(3.5) and pl[1].trans == pytest.approx(0.5)
    assert total_duration(p) == pytest.approx(7.5)
    # incoming clip becomes active after the transition midpoint
    assert active_clip(pl, 3.6).index == 0 and active_clip(pl, 3.8).index == 1


def test_speed_changes_duration():
    p = proj({"in": 0, "out": 4, "speed": 2.0})
    assert total_duration(p) == pytest.approx(2.0)


def test_map_words_follows_cuts_and_speed():
    p = proj({"in": 0, "out": 2}, {"in": 5, "out": 7, "speed": 2.0})
    p["captions"]["words"] = [
        {"id": "w1", "assetId": "a1", "start": 0.5, "end": 0.8, "text": "kept"},
        {"id": "w2", "assetId": "a1", "start": 3.0, "end": 3.3, "text": "cut"},
        {"id": "w3", "assetId": "a1", "start": 6.0, "end": 6.4, "text": "fast"},
    ]
    w = {x["text"]: x for x in map_words(p)}
    assert "cut" not in w
    assert w["kept"]["start"] == pytest.approx(0.5)
    assert w["fast"]["start"] == pytest.approx(2 + (6.0 - 5) / 2) and w["fast"]["end"] == pytest.approx(2 + 1.4 / 2)


def test_slice_project_rebases():
    p = proj({"in": 0, "out": 4}, {"in": 5, "out": 9})
    s = slice_project(p, 3.0, 5.0)
    cl = s["tracks"]["main"]["clips"]
    assert [round(c["in"], 3) for c in cl] == [3.0, 5.0] and round(cl[1]["out"], 3) == 6.0


# ---------------------------------------------------------------- geometry

def test_fill_and_fit_geometry():
    c = make_clip(ASSET)
    g = clip_geometry(c, ASSET, 1080, 1920)
    assert g.scaled_h == 1920 and g.scaled_w >= 1080
    c["transform"]["fit"] = "fit"
    g = clip_geometry(c, ASSET, 1080, 1920)
    assert g.scaled_w == 1080 and g.scaled_h < 1920


def test_tilt_auto_zoom_hides_corners():
    c = make_clip(ASSET)
    c["enhance"]["tilt"] = 4.0
    g = clip_geometry(c, ASSET, 1920, 1080)
    assert g.rot_zoom > 1.0 and g.residual == pytest.approx(4.0)
    c["enhance"]["tilt"] = 90.0
    assert clip_geometry(c, ASSET, 1920, 1080).quarter == 1


def test_reframe_moves_subject_towards_centre():
    c = make_clip(ASSET)
    c["enhance"]["reframe"] = {"cx": 0.75, "cy": 0.4, "zoom": 1.0}
    g = clip_geometry(c, ASSET, 1080, 1920)
    x, _ = g.src_to_canvas(0.75, 0.4)
    assert abs(x - 540) < 2


# ---------------------------------------------------------------- captions

def test_chunking_respects_limits_and_sentences():
    words = [{"text": t, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, t in enumerate("one two three. four five six seven".split())]
    ch = chunk_words(words, {"maxWords": 3, "maxChars": 30})
    assert [len(c) for c in ch] == [3, 3, 1]


def test_fonts_and_telugu():
    assert is_telugu("నమస్కారం") and not is_telugu("hello")
    assert font_for("నమస్కారం", "Inter") == "Noto Sans Telugu"
    assert font_for("నమస్కారం", "Inter Black") == "Noto Sans Telugu Black"  # weight-matched
    assert text_width("HELLO", "Montserrat", 80) > text_width("HI", "Montserrat", 80) > 0
    assert text_width("W", "Montserrat", 80, True) > text_width("W", "Montserrat", 80, False)


def test_keywords_prefer_content_words():
    text = "today I will show you three simple tips to grow your instagram".split()
    words = [{"text": t, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, t in enumerate(text)]
    s = score_words(words)
    assert s[text.index("instagram")] > s[text.index("you")]
    picks = pick_keywords(words, ratio=0.2, min_gap=0)
    assert all(text[i] not in {"i", "you", "to", "your", "will"} for i in picks)


def test_caption_presets_complete():
    for name, st in CAPTION_PRESETS.items():
        for k in ("font", "size", "color", "hlColor", "animation", "maxWords"):
            assert k in st, (name, k)


# ---------------------------------------------------------------- looks

@pytest.mark.parametrize("look", [k for k in LOOKS if k != "none"])
def test_looks_keep_range_and_protect_skin(look, tmp_path):
    rgb = np.random.default_rng(0).random((500, 3)).astype(np.float32)
    out = apply_look(rgb, look)
    assert out.shape == rgb.shape and out.min() >= 0 and out.max() <= 1
    skin = np.array([[0.85, 0.62, 0.5]], np.float32)
    if look not in ("bw", "vintage", "golden", "moody", "film"):
        assert np.abs(apply_look(skin, look) - skin).max() < 0.12  # skin stays natural
    f = write_cube(tmp_path / f"{look}.cube", look, 0.8, size=9)
    lines = [ln for ln in f.read_text().splitlines() if ln and ln[0].isdigit() or ln.startswith("-")]
    assert len(lines) == 9 ** 3


# ---------------------------------------------------------------- assistant planner

CASES = {
    "Make my video look professional": {"auto_enhance", "audio_preset"},
    "Add animated captions": {"add_captions"},
    "Highlight important words above my head": {"keywords_above_head"},
    "Improve my audio": {"audio_preset"},
    "Make my posture and framing look straight": {"straighten", "reframe"},
    "Apply DSLR-style enhancement": {"set_look"},
    "Add smooth transitions": {"add_transitions"},
    "Create a professional Instagram Reel": {"professional_reel"},
    "Remove unnecessary pauses": {"remove_silences"},
}


@pytest.mark.parametrize("text,expected", CASES.items())
def test_local_planner_understands_requests(text, expected):
    ops = {o["op"] for o in local_plan(text)["ops"]}
    assert expected <= ops, (text, ops)


def test_planner_details():
    r = local_plan('Add Telugu captions in karaoke style and a title "3 TIPS" then make it 16:9 and speed it up to 1.5x')
    by = {o["op"]: o["args"] for o in r["ops"]}
    assert by["add_captions"]["language"] == "te" and by["add_captions"]["style"] == "karaoke"
    assert by["add_title"]["text"] == "3 TIPS" and by["set_aspect"]["aspect"] == "16:9" and by["set_speed"]["speed"] == 1.5
    assert "remove_background" not in by and "background" not in by  # never removes the background unasked


def test_plan_without_key_is_local():
    assert plan("add captions", new_project())["planner"] == "local"
