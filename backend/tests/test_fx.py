"""The 51 effects from claude-video-effects on the FX track."""
from __future__ import annotations

import copy
import io
import subprocess

import numpy as np
import pytest
from PIL import Image

from app import ffutil, jobs, storage
from app.assistant.ops import run_ops
from app.assistant.planner import local_plan
from app.config import FFMPEG
from app.fx import engine
from app.fx.catalog import catalog
from app.render import export as ex
from app.render import fxbake
from app.render.graph import compile_project
from app.render.timeline import slice_project
from app.schema import make_item


def test_catalog_lists_all_51_effects_and_looks():
    c = catalog()
    plain = [e for e in c if e["kind"] != "look"]
    assert len(plain) == 70 and len(engine.EFFECTS) == 70  # 51 from the repo + 8 explainer cards + AI picture + 10 motion graphics
    assert {e["fx"] for e in plain} == set(engine.EFFECTS)
    assert {e["fx"] for e in c if e["kind"] == "look"} == {"glitter-spotlight", "cover-star:editorial", "liquid-glass-graph:bento"}
    for e in c:
        assert e["label"] and e["desc"]


@pytest.fixture(scope="module")
def base_clip(talk_project, tmp_path_factory):
    """A 2.4 s 9:16 picture of the speaker, as the FX engine receives it."""
    p = storage.full_project(talk_project["pid"])
    r = jobs.run_inline(run_ops, p["id"], p, [{"op": "reframe"}])
    q = r["project"]
    q["assets"] = storage.load_assets(p["id"])
    out = tmp_path_factory.mktemp("fx") / "base.mp4"
    g = compile_project(slice_project(q, 1.0, 3.4), 270, 480, 30, storage.cache_dir(p["id"]), base_size=(1080, 1920),
                        want_audio=False, base_only=True)
    ffutil.run(g.args() + ["-map", f"[{g.vout}]", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-t", "2.4", str(out)])
    return out


def _frame(path, t, w=270):
    r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={w}:-2",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, w, 3).astype(np.int16)


@pytest.mark.parametrize("fx", [e["fx"] for e in catalog()])
def test_every_effect_changes_the_picture(base_clip, tmp_path, fx):
    multi = {"lineup": "SELECT|FROM|WHERE|GROUP BY|JOIN", "over-the-shoulder-zoom": "Views"}  # one label is fine too
    d = {"fx": fx, "start": 0.3, "end": 2.3, "text": multi.get(fx.split(":")[0], "SQL")}
    if fx == "ai-image":   # needs a picture: a test card
        pic = tmp_path / "pic.png"
        Image.new("RGB", (300, 400), (220, 40, 120)).save(pic)
        d["image"] = str(pic)
    if ":" in fx:
        d["fx"], d["look"] = fx.split(":", 1)
    out = tmp_path / "still.png"
    engine.run(str(base_clip), str(out), [d], width=270, stills=["1.6"])
    got = np.asarray(Image.open(out).convert("RGB"), np.int16)
    ref = _frame(base_clip, 1.6)
    h = min(len(got), len(ref))
    assert np.abs(got[:h] - ref[:h]).mean() > 0.8, f"{fx} left the frame unchanged"


def test_add_fx_op_and_aliases(project):
    r = jobs.run_inline(run_ops, project["id"], copy.deepcopy(project), [
        {"op": "add_fx", "args": {"fx": "glitter", "start": 1, "duration": 2, "text": "SQL"}},
        {"op": "add_fx", "args": {"fx": "Liquid Glass", "start": 4, "opts": {"to": "197K"}}},
        {"op": "add_fx", "args": {"fx": "cover", "start": 8}}])
    items = r["project"]["tracks"]["fx"]["items"]
    assert [i["fx"] for i in items] == ["glitter-spotlight", "liquid-glass-graph", "cover-star"]
    assert items[1]["opts"]["to"] == "197K" and items[0]["duration"] == 2
    with pytest.raises(ValueError):
        jobs.run_inline(run_ops, project["id"], copy.deepcopy(project), [{"op": "add_fx", "args": {"fx": "nope"}}])


def test_planner_understands_effect_requests():
    assert [o["args"]["fx"] for o in local_plan("add glitter spotlight with \"SQL\"")["ops"]] == ["glitter-spotlight"]
    ops = local_plan("add the orbit effect and a backdrop word \"JOIN\" when I say join")["ops"]
    by = {o["args"]["fx"]: o["args"] for o in ops}
    assert "orbit" in by and by["backdrop-word"]["at_word"] == "join" and by["backdrop-word"]["text"] == "JOIN"
    assert not [o for o in local_plan("make the video look professional")["ops"] if o["op"] == "add_fx"]


def test_fx_track_in_frames_and_export(project):
    p = copy.deepcopy(project)
    p["tracks"]["main"]["clips"][0]["out"] = 6.0
    p["captions"]["enabled"] = False
    p["tracks"]["fx"]["items"] = [make_item("fx", fx="backdrop-word", start=1.0, duration=2.0, text="SQL"),
                                  make_item("fx", fx="moody", start=4.0, duration=1.2)]
    segs = fxbake.segments(p)
    assert [(round(a, 2), round(b, 2)) for a, b, _ in segs] == [(0.6, 3.4), (3.6, 5.6)]
    with_fx = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, 2.0, 270))), np.int16)
    q = copy.deepcopy(p)
    q["tracks"]["fx"]["hidden"] = True
    without = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], q, 2.0, 270))), np.int16)
    assert np.abs(with_fx - without).mean() > 3
    outside_a = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], p, 3.5, 270))), np.int16)
    outside_b = np.asarray(Image.open(io.BytesIO(ex.render_frame(p["id"], q, 3.5, 270))), np.int16)
    assert np.abs(outside_a - outside_b).mean() < 1.0  # untouched between effects
    res = jobs.run_inline(ex.export, p["id"], p, {"preset": "reel", "resolution": "720p", "quality": "draft", "qc": False})
    out = storage.exports_dir(p["id"]) / res["file"]
    info = ffutil.probe(out)
    assert abs(info["duration"] - 6.0) < 0.15 and info["hasAudio"]
    a, b = _frame(out, 2.0, 270), _frame(out, 0.3, 270)
    assert np.abs(a - b).mean() > 3  # the backdrop word is in the exported file
