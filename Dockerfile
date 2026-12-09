# Reel Studio: one image with the built editor UI and the Python/FFmpeg engine.
#   docker build -t reel-studio .
#   docker run -p 8000:8000 -e STUDIO_PASSWORD=change-me -v reel-data:/data reel-studio

# ---- 1. build the React editor
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. runtime: Ubuntu 24.04 ships FFmpeg 6.1 with libass, vid.stab, RNNoise (arnndn)
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg python3 python3-venv ca-certificates curl \
        libgl1 libglib2.0-0 libegl1 libgles2 \
    && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install -r /app/backend/requirements.txt

# RNNoise voice model for "AI" noise removal (BSD-licensed, ~300 KB)
RUN mkdir -p /opt/models/rnnoise && curl -fsSL -o /opt/models/rnnoise/sh.rnnn \
    https://raw.githubusercontent.com/GregorR/rnnoise-models/master/somnolent-hogwash-2018-09-01/sh.rnnn

COPY backend/app /app/backend/app
COPY --from=ui /ui/dist /app/frontend/dist

# Projects, uploads, exports and downloaded speech models live in /data (mount a volume).
ENV STUDIO_DATA=/data STUDIO_RNNOISE_MODEL=/opt/models/rnnoise/sh.rnnn \
    STUDIO_WHISPER_MODEL=small PORT=8000
VOLUME /data
WORKDIR /app/backend
RUN useradd --create-home --uid 10001 studio && mkdir -p /data && chown studio /data
USER studio
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD curl -fs http://127.0.0.1:${PORT}/healthz || exit 1
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --timeout-keep-alive 75"]
