"""Shared fixtures. Tests run against a throw-away data directory and generated media.

Speech models: set STUDIO_TEST_MODELS to an existing models folder to reuse downloads
(the default reuses studio/data/models if present, else downloads Whisper "base").
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
STUDIO = BACKEND.parent
sys.path.insert(0, str(BACKEND))

_tmp = Path(tempfile.mkdtemp(prefix="studio-test-"))
os.environ["STUDIO_DATA"] = str(_tmp)
os.environ.setdefault("STUDIO_WHISPER_MODEL", "base")
os.environ.setdefault("STUDIO_AI_IMAGES", "off")  # tests never call online image services (test_ai_visuals fakes them)
os.environ.pop("ANTHROPIC_API_KEY", None)
_models = Path(os.environ.get("STUDIO_TEST_MODELS", STUDIO / "data" / "models"))
if _models.is_dir():
    (_tmp / "models").symlink_to(_models, target_is_directory=True)

from tests import fixtures  # noqa: E402


@pytest.fixture(scope="session")
def media() -> dict:
    return fixtures.build()


@pytest.fixture(scope="session")
def talk_project(media):
    """A project with talk.mp4 imported and placed on the main track."""
    from app import jobs, storage
    from app.media.ingest import ingest
    from app.schema import make_clip

    p = storage.create_project("test", "9:16")
    pid = p["id"]
    assets = {}
    for name in ("talk", "music", "green"):
        aid = f"m_{name}"
        src = media[name]
        d = storage.media_dir(pid, aid)
        dst = d / f"source{src.suffix}"
        shutil.copy(src, dst)
        storage.update_asset(pid, aid, id=aid, name=src.name, path=str(dst))
        assets[name] = jobs.run_inline(ingest, pid, aid, str(dst))
    p["tracks"]["main"]["clips"] = [make_clip(assets["talk"])]
    storage.save_project(p)
    return {"pid": pid, "assets": assets}


@pytest.fixture()
def project(talk_project):
    """Fresh full project document (with assets) for each test."""
    from app import storage
    return storage.full_project(talk_project["pid"])


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_tmp, ignore_errors=True)
