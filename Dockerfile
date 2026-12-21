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
        libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 libgbm1 libxkbcommon0 \
        libxcomposite1 libxdamage1 libxrandr2 libasound2t64 libpango-1.0-0 libcairo2 libxshmfence1 \
        fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Node.js (from the UI build stage) for the animation clips: HyperFrames renders their
# HTML templates in a headless Chrome
COPY --from=ui /usr/local/bin/node /usr/local/bin/node
COPY --from=ui /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install -g --no-audit --no-fund hyperframes@0.8.34

RUN python3 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install -r /app/backend/requirements.txt

# RNNoise voice model for "AI" noise removal (BSD-licensed, ~300 KB)
RUN mkdir -p /opt/models/rnnoise && curl -fsSL -o /opt/models/rnnoise/sh.rnnn \
    https://raw.githubusercontent.com/GregorR/rnnoise-models/master/somnolent-hogwash-2018-09-01/sh.rnnn

COPY backend/app /app/backend/app
RUN cd /app/backend/app/anims/kit && npm install --no-audit --no-fund --omit=dev
COPY --from=ui /ui/dist /app/frontend/dist

# Projects, uploads, exports and downloaded speech models live in /data (mount a volume).
ENV STUDIO_DATA=/data STUDIO_RNNOISE_MODEL=/opt/models/rnnoise/sh.rnnn \
    STUDIO_WHISPER_MODEL=small PORT=8000
VOLUME /data
WORKDIR /app/backend
RUN useradd --create-home --uid 10001 studio && mkdir -p /data && chown studio /data
USER studio
# Warm up: render one small animation so HyperFrames fetches its headless Chrome into the
# image (otherwise the first animation downloads it at run time)
RUN cd /app/backend && python3 -c "from pathlib import Path; from app.anims.render import render; \
print(render('graph', {}, Path('/tmp/warm'))[0])" && rm -rf /tmp/warm || echo "animation warm-up skipped"
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD curl -fs http://127.0.0.1:${PORT}/healthz || exit 1
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --timeout-keep-alive 75"]
