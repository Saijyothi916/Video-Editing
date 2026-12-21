"""Animation clips (claude-animation-skills templates rendered with HyperFrames)."""
from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from app import ffutil, storage
from app.anims import render as A

ok, why = A.available()
needs_node = pytest.mark.skipif(not ok, reason=why or "animations unavailable")


def test_catalog_and_validation():
    kinds = [a["kind"] for a in A.catalog()]
    assert kinds == ["graph", "map-route", "breakdown", "minimalistic-graphics", "dan-koe", "kurzgesagt", "low-poly", "minecraft"]
    s = A.validate("graph", {"values": "0, 5, 20, 100", "labels": "Q1, Q2, Q3, Q4", "final": 250000})
    assert s["values"] == [0, 5, 20, 100] and s["labels"] == ["Q1", "Q2", "Q3", "Q4"] and s["final"] == 250000
    assert A.validate("map-route", {"places": "A, B"})["places"] == ["A", "B", "", "", ""]
    assert A.validate("breakdown", {"labels": "Glass :: 0.6 mm\nScreen"})["labels"][:2] == [["Glass", "0.6 mm"], ["Screen", ""]]
    for kind, bad in [("graph", {"values": "5"}), ("dan-koe", {"depth": 3}), ("minimalistic-graphics", {"lines": "a\nb\nc"}),
                      ("map-route", {"destination": ""}), ("breakdown", {"accent": "red"}), ("low-poly", {"sign": "ÉCOLE!"}),
                      ("nope", {})]:
        with pytest.raises(ValueError):
            A.validate(kind, bad)


@needs_node
@pytest.mark.parametrize("kind,spec,dur", [("graph", {"label": "Revenue", "values": "1,2,4,9,20", "final": 20000, "prefix": "$"}, 4.0),
                                           ("dan-koe", {"lines": "one query.\nthen the next.", "depth": 7}, 0.3 + 6 * 0.25 + 0.27 + 1.43)])
def test_render_2d_animations(tmp_path, kind, spec, dur):
    out, _ = A.render(kind, spec, tmp_path)
    info = ffutil.probe(out)
    assert (info["width"], info["height"]) == (1080, 1920) and abs(info["duration"] - dur) < 0.1
    assert A.render(kind, spec, tmp_path)[0] == out  # cached


@needs_node
@pytest.mark.skipif(not os.environ.get("STUDIO_SLOW_TESTS"), reason="3D scenes take minutes without a GPU")
def test_render_3d_animation(tmp_path):
    out, _ = A.render("map-route", {"destination": "Data Lab", "minutes": 7, "distance": 1.9}, tmp_path)
    assert ffutil.probe(out)["width"] == 1080


@needs_node
def test_api_makes_a_media_clip():
    from app.main import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "anim"}).json()["id"]
    assert c.post(f"/api/projects/{pid}/animations", json={"kind": "graph", "spec": {"values": "1"}}).status_code == 400
    j = c.post(f"/api/projects/{pid}/animations", json={"kind": "minimalistic-graphics", "spec": {"steps": 4}}).json()
    t0 = time.time()
    while time.time() - t0 < 300:
        j = c.get(f"/api/jobs/{j['id']}").json()
        if j["status"] in ("done", "error"):
            break
        time.sleep(0.5)
    assert j["status"] == "done", j
    a = storage.load_assets(pid)[j["result"]["id"]]
    assert a["status"] == "ready" and a["kind"] == "video" and a["animation"]["kind"] == "minimalistic-graphics"
    assert c.get("/api/health").json()["animations"] is True
