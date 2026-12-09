"""HTTP API tests through FastAPI's TestClient (upload → ingest job → edit → frame → export)."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def wait(job_id: str, timeout: float = 300) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.2)
    raise TimeoutError(job_id)


@pytest.fixture(scope="module")
def api_project(media):
    p = client.post("/api/projects", json={"name": "api", "aspect": "9:16"}).json()
    with open(media["talk"], "rb") as f:
        r = client.post(f"/api/projects/{p['id']}/media", files={"file": ("talk.mp4", f, "video/mp4")})
    assert r.status_code == 200
    j = wait(r.json()["job"]["id"])
    assert j["status"] == "done", j
    aid = r.json()["asset"]["id"]
    data = client.get(f"/api/projects/{p['id']}").json()
    proj, asset = data["project"], data["assets"][aid]
    cat = client.get("/api/catalog").json()
    proj["tracks"]["main"]["clips"] = [{**cat["defaults"]["clip"], "id": "c1", "assetId": aid, "in": 0, "out": asset["duration"]}]
    assert client.put(f"/api/projects/{p['id']}", json=proj).status_code == 200
    return proj, aid


def test_health_and_catalog():
    h = client.get("/api/health").json()
    assert h["ok"] and h["ffmpeg"]
    c = client.get("/api/catalog").json()
    for k in ("captionPresets", "looks", "transitions", "stickers", "fonts", "exportPresets", "ops", "defaults", "fontFiles"):
        assert c[k], k
    reg = c["fontFiles"]["Montserrat"][0]
    assert client.get(f"/api/fonts/{reg}").status_code == 200
    assert client.get("/api/fonts/..%2Fconfig.py").status_code == 404


def test_rejects_unsupported_upload(api_project):
    proj, _ = api_project
    r = client.post(f"/api/projects/{proj['id']}/media", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


def test_media_files_served(api_project):
    proj, aid = api_project
    for name in ("proxy.mp4", "thumbs.jpg", "thumbs.json", "waveform.json", "thumb.jpg"):
        assert client.get(f"/api/projects/{proj['id']}/media/{aid}/{name}").status_code == 200, name
    assert client.get(f"/api/projects/{proj['id']}/media/{aid}/source.mp4").status_code == 404


def test_frame_endpoint(api_project):
    proj, _ = api_project
    r = client.post(f"/api/projects/{proj['id']}/frame", json={"project": proj, "t": 1.0, "width": 360})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and len(r.content) > 3000


def test_ops_plan_and_derived_status(api_project):
    proj, _ = api_project
    plan = client.post(f"/api/projects/{proj['id']}/assistant/plan", json={"project": proj, "instruction": "Remove unnecessary pauses"}).json()
    assert plan["ops"][0]["op"] == "remove_silences"
    j = wait(client.post(f"/api/projects/{proj['id']}/ops", json={"project": proj, "ops": plan["ops"]}).json()["id"])
    assert j["status"] == "done" and len(j["result"]["project"]["tracks"]["main"]["clips"]) >= 3
    p2 = j["result"]["project"]
    p2["tracks"]["main"]["clips"][0]["background"]["mode"] = "blur"
    st = client.post(f"/api/projects/{proj['id']}/derived-status", json={"project": p2}).json()
    first = p2["tracks"]["main"]["clips"][0]["id"]
    assert st[first]["ready"] is False and len(st) == 1


def test_export_and_download(api_project):
    proj, _ = api_project
    p = {**proj}
    p["tracks"]["main"]["clips"][0]["out"] = 2
    assert client.post(f"/api/projects/{proj['id']}/export", json={"project": p, "options": {"resolution": "4k"}}).status_code == 400
    j = wait(client.post(f"/api/projects/{proj['id']}/export", json={"project": p, "options": {"preset": "reel", "resolution": "720p", "quality": "draft"}}).json()["id"])
    assert j["status"] == "done", j
    r = client.get(j["result"]["url"] + "?download=1")
    assert r.status_code == 200 and "attachment" in r.headers.get("content-disposition", "") and len(r.content) > 10_000
    assert any(e["file"] == j["result"]["file"] for e in client.get(f"/api/projects/{proj['id']}/exports").json())


def test_projects_list_and_delete():
    p = client.post("/api/projects", json={"name": "tmp"}).json()
    assert any(x["id"] == p["id"] for x in client.get("/api/projects").json())
    assert client.delete(f"/api/projects/{p['id']}").status_code == 200
    assert client.get(f"/api/projects/{p['id']}").status_code == 404
