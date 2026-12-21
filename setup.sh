#!/usr/bin/env bash
# One-time setup: Python deps, frontend build, optional RNNoise voice model.
#   ./setup.sh            install everything
#   ./setup.sh --rnnoise  also download the RNNoise model used by "AI" noise removal
set -euo pipefail
cd "$(dirname "$0")"

command -v ffmpeg >/dev/null || { echo "FFmpeg is required (e.g. 'brew install ffmpeg' or 'apt install ffmpeg')."; exit 1; }
filters=$(ffmpeg -hide_banner -filters 2>/dev/null)
grep -q " ass " <<<"$filters" || echo "warning: FFmpeg lacks libass: captions and text graphics will not render"
grep -q "vidstabdetect" <<<"$filters" || echo "warning: FFmpeg lacks vid.stab: stabilisation will not work"

if [[ "$(uname)" == "Linux" ]] && ! ldconfig -p 2>/dev/null | grep -q libEGL.so.1; then
  echo "warning: libEGL is missing; MediaPipe background effects need it (apt install libegl1 libgles2)"
fi
python3 -m pip install -r backend/requirements.txt
(cd frontend && npm install --no-audit --no-fund && npm run build)
# animation clips: the templates' libraries (GSAP, three.js); HyperFrames is fetched by npx on first use
(cd backend/app/anims/kit && npm install --no-audit --no-fund)

if [[ "${1:-}" == "--rnnoise" ]]; then
  mkdir -p data/models/rnnoise
  curl -fL -o data/models/rnnoise/sh.rnnn \
    https://raw.githubusercontent.com/GregorR/rnnoise-models/master/somnolent-hogwash-2018-09-01/sh.rnnn
  echo "RNNoise model installed."
fi
echo "Done. Start with ./run.sh and open http://localhost:8000"
