"""Paths and runtime settings. Everything is overridable with environment variables."""
from __future__ import annotations

import functools
import os
import shutil
import subprocess
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
STUDIO_DIR = APP_DIR.parent.parent
ASSETS_DIR = APP_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
YUNET_MODEL = ASSETS_DIR / "yunet.onnx"
SELFIE_MODEL = ASSETS_DIR / "selfie_segmenter.tflite"

DATA_DIR = Path(os.environ.get("STUDIO_DATA", STUDIO_DIR / "data")).resolve()
PROJECTS_DIR = DATA_DIR / "projects"
MODELS_DIR = DATA_DIR / "models"
FRONTEND_DIST = STUDIO_DIR / "frontend" / "dist"

# Optional RNNoise model for ffmpeg's arnndn filter (downloaded by setup.sh, not bundled).
RNNOISE_MODEL = Path(os.environ.get("STUDIO_RNNOISE_MODEL", MODELS_DIR / "rnnoise" / "sh.rnnn"))

FFMPEG = os.environ.get("STUDIO_FFMPEG", shutil.which("ffmpeg") or "ffmpeg")
FFPROBE = os.environ.get("STUDIO_FFPROBE", shutil.which("ffprobe") or "ffprobe")

# Whisper model size: tiny | base | small | medium | large-v3. Bigger = better (esp. Telugu), slower.
WHISPER_MODEL = os.environ.get("STUDIO_WHISPER_MODEL", "small")
WHISPER_DEVICE = os.environ.get("STUDIO_WHISPER_DEVICE", "auto")  # auto | cpu | cuda

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ASSISTANT_MODEL = os.environ.get("STUDIO_ASSISTANT_MODEL", "claude-opus-5-5")

# Hosting. When STUDIO_PASSWORD is set, every page and API call needs HTTP Basic auth
# (user STUDIO_USER, default "studio"). Always set it before exposing the app to a network.
STUDIO_USER = os.environ.get("STUDIO_USER", "studio")
STUDIO_PASSWORD = os.environ.get("STUDIO_PASSWORD", "")
MAX_UPLOAD_MB = int(os.environ.get("STUDIO_MAX_UPLOAD_MB", "2000"))

for d in (PROJECTS_DIR, MODELS_DIR):
    d.mkdir(parents=True, exist_ok=True)


@functools.lru_cache(maxsize=1)
def hw_encoders() -> dict:
    """Probe which hardware H.264 encoders really work on this machine (compiled-in is not enough)."""
    found = {}
    for enc in ("h264_nvenc", "h264_qsv", "h264_videotoolbox"):
        try:
            r = subprocess.run(
                [FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                 "-c:v", enc, "-f", "null", "-"],
                capture_output=True, timeout=20)
            found[enc] = r.returncode == 0
        except Exception:
            found[enc] = False
    return found


def rnnoise_available() -> bool:
    return RNNOISE_MODEL.is_file()
