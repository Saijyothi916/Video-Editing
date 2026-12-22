# Deploying Reel Studio for other people

Reel Studio runs as one Docker container: the editor UI plus the video engine (FFmpeg, Whisper,
OpenCV, MediaPipe). Nobody needs Claude Code to use it, only a web browser.

Every push to `main` builds and publishes the image (see `.github/workflows/docker.yml`):

```
ghcr.io/saijyothi916/video-editing:latest
```

> **First time only:** on GitHub, open your profile → **Packages** → `video-editing` →
> **Package settings** → **Change visibility → Public**. Otherwise only you can pull it.

## Before you share it: what "multi-user" means here

- **One shared password.** Set `STUDIO_PASSWORD`. The browser asks for user `studio` (or
  `STUDIO_USER`) and that password. Without it, anyone who can reach the URL can open, edit and
  delete every project.
- **One shared workspace.** Everyone who signs in sees the same project list. It's built for you
  and a few trusted people (a team or a small agency), not public sign-ups. Separate accounts
  would need a login system, which is not built.
- **Use HTTPS** when it's on the internet (Render does this for you; on a VPS use Caddy, below).
  The password travels with every request.
- **Resources.** Video work is CPU-heavy. Plan for **≥2 GB RAM** (4 GB is comfortable) and
  **≥2 CPUs** for reasonable render speed; more CPUs means faster exports. Free
  hosting tiers (512 MB) will not work. Disk: about 3× the size of the footage people upload.

## Option 1: one computer, shared on your home or office network (free)

On any Mac, Windows or Linux machine with [Docker Desktop](https://www.docker.com/products/docker-desktop/):

```bash
docker run -d --name reel-studio -p 8000:8000 \
  -e STUDIO_PASSWORD=choose-a-password \
  -v reel-data:/data --restart unless-stopped \
  ghcr.io/saijyothi916/video-editing:latest
```

Open http://localhost:8000. Others on the same Wi-Fi open `http://<that computer's IP>:8000`.
Projects persist in the `reel-data` volume across restarts and upgrades.

Upgrade: `docker pull ghcr.io/saijyothi916/video-editing:latest`, then remove and re-run the
container (the data volume stays).

## Option 2: Render.com (easiest public URL, paid plan, check Render's current pricing)

1. Create a Render account and connect your GitHub.
2. **New → Blueprint** → choose `Saijyothi916/video-editing`. Render reads `render.yaml`:
   Docker build, a 20 GB disk at `/data`, a health check and a generated password.
3. After the first deploy, find the password under the service's **Environment** tab
   (`STUDIO_PASSWORD`) and share the `https://reel-studio-….onrender.com` URL with it.

Render's `standard` plan (2 GB) works. `pro` (4 GB, 2 CPUs) is noticeably faster for exports and
background effects.

## Option 3: your own server/VPS with HTTPS (Hetzner, DigitalOcean, etc.)

On an Ubuntu server with Docker installed, pointing a domain (e.g. `studio.example.com`) at it:

```bash
git clone https://github.com/Saijyothi916/video-editing && cd video-editing
echo "STUDIO_PASSWORD=choose-a-long-password" > .env
docker compose up -d                      # app on port 8000
```

Add automatic HTTPS with [Caddy](https://caddyserver.com/docs/install) (`/etc/caddy/Caddyfile`):

```
studio.example.com {
    reverse_proxy 127.0.0.1:8000
    request_body {
        max_size 2GB
    }
}
```

Then `sudo systemctl reload caddy`, and close port 8000 to the outside (`ufw deny 8000`).

## Settings (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `STUDIO_PASSWORD` | *(none: open!)* | Password for the whole app. Always set it when shared. |
| `STUDIO_USER` | `studio` | Username for the browser sign-in prompt |
| `STUDIO_WHISPER_MODEL` | `small` | `medium`/`large-v3` for better Telugu (slower, needs more RAM; use a 4 GB+ instance) |
| `STUDIO_MAX_UPLOAD_MB` | `2000` | Largest accepted upload |
| `ANTHROPIC_API_KEY` | *(none)* | Optional: the AI assistant plans with Claude (billed to that key) |
| `STUDIO_AI_IMAGES` | `auto` | Online AI pictures: `auto`, `gemini`, `openai`, `pollinations` (free) or `off` |
| `GEMINI_API_KEY` | *(none)* | Optional: Google Gemini pictures and Veo video clips (billed to that key) |
| `OPENAI_API_KEY` | *(none)* | Optional: OpenAI pictures and Sora video clips (billed to that key) |
| `STUDIO_AI_VIDEO` | `auto` | AI video clips: `auto` (whichever key is set), `veo`, `sora` or `off`; switched on per edit |
| `STUDIO_AI_VIDEO_MAX` / `STUDIO_AI_VIDEO_SECONDS` | `2` / `4` | Cost cap: clips per video and seconds per clip |
| `PORT` | `8000` | Port inside the container (platforms like Render set it) |

The first caption job downloads the Whisper model (about 0.5 GB for `small`) into `/data/models`.
It is reused after that.

## Checking a deployment

```bash
curl https://your-url/healthz          # {"ok":true}, no password needed
cd frontend && STUDIO_PASSWORD=… node e2e/editor.e2e.mjs https://your-url
```

The end-to-end test creates a project, imports a clip, runs the AI assistant and exports a Reel.
It needs Node and Playwright, and leaves one "E2E reel" project behind, which you can delete.
