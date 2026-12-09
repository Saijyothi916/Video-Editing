"""Password protection and upload limit used when the app is hosted."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)


def test_open_when_no_password(monkeypatch):
    monkeypatch.setattr(main, "STUDIO_PASSWORD", "")
    assert client.get("/api/health").status_code == 200


def test_password_required(monkeypatch):
    monkeypatch.setattr(main, "STUDIO_PASSWORD", "s3cret")
    r = client.get("/api/projects")
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")
    assert client.get("/", auth=("studio", "wrong")).status_code == 401
    assert client.get("/api/projects", auth=("other", "s3cret")).status_code == 401
    assert client.get("/api/projects", auth=("studio", "s3cret")).status_code == 200
    assert client.get("/healthz").status_code == 200  # platform health checks stay open


def test_upload_limit(monkeypatch):
    monkeypatch.setattr(main, "STUDIO_PASSWORD", "")
    monkeypatch.setattr(main, "MAX_UPLOAD_MB", 1)
    r = client.post("/api/projects/x/media", content=b"0" * (2 * 1024 * 1024),
                    headers={"content-type": "application/octet-stream"})
    assert r.status_code == 413
