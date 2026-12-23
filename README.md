# Reel Studio

A local-first AI video editor for Instagram Reels, YouTube Shorts and YouTube. All video, audio
and AI processing runs on your own machine using FFmpeg and local models. The only optional
cloud call is the Claude planner for the AI assistant, and it is used only if you set an API key.

![Editor](docs/editor.png)

- **Editor:** React 18 + Vite + TypeScript, in the browser.
- **Engine:** Python FastAPI backend that compiles your project into one FFmpeg filter graph.
- **Architecture, stack and folder layout:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start

```bash
git clone https://github.com/Saijyothi916/video-editing && cd video-editing
./setup.sh              # Python deps, builds the UI. Add --rnnoise for the AI noise model
./run.sh                # open http://localhost:8000
```

You need Python 3.10+, Node 18+ and FFmpeg 5+ built with libx264, libass and vid.stab. Most
distro and Homebrew builds include these, and `setup.sh` warns if they are missing. On Linux,
the background effects (MediaPipe) also need `libegl1 libgles2` from your package manager.

Options:

| Environment variable | Effect |
|---|---|
| `STUDIO_WHISPER_MODEL=medium` | Bigger speech model (default `small`). Use `medium` or `large-v3` for Telugu. |
| `ANTHROPIC_API_KEY=…` | The assistant plans edits with Claude (`claude-opus-5-5`). Without a key it uses the offline planner. |
| `STUDIO_DATA=/path` | Where projects, caches and downloaded models live (default `data/`). |
| `./run.sh --dev` | API with auto-reload plus the Vite dev server on :5173. |

Your original files are never modified. The browser previews light proxies, and exports always
read the full-quality originals.

## Sharing it with others (no Claude Code needed)

Run it as a Docker container on a computer on your network, on Render.com, or on your own
server. People then use it from a web browser with a shared password. Step-by-step guide:
**[DEPLOY.md](DEPLOY.md)**.

```bash
docker run -d -p 8000:8000 -e STUDIO_PASSWORD=choose-a-password -v reel-data:/data \
  ghcr.io/saijyothi916/video-editing:latest
```

## How the preview works

- **Playing:** the preview plays the proxy videos. Colour, captions, text and stickers are
  approximated in the browser, and transitions show as cuts. The badge says **Live preview**.
- **Paused (default):** the server renders the exact frame through the same FFmpeg graph used
  for export, and the badge turns green: **● Exact render**. What you see then is what you get.

## Features: how each one works

"Local" means it runs on your machine and needs no account or network. Models are downloaded
once on first use.

### Home screen: one box, one ▶ START

Type what you want, paste your script, or both (instructions first, then a line `Script:` and your full script
from start to end, one caption line per line; `[card]` / `[challenge]` / `[outro]` tags and `*word*` highlights work); attach your video and/or voice with ＋ (or speak with 🎤);
press **▶ START**. The studio works out the editing style, language (Telugu script → Telugu) and format
(“youtube” → 16:9, “square” → 1:1) from the text and shows them as chips (**change** to override). Text that
reads like a script (3+ lines, 3+ sentences, 30+ words, or Telugu) becomes the exact words on screen; a short
instruction is applied as instructions. **Text alone** (no footage) makes a text video: a moving colour
background, your lines as big animated captions timed for reading, matching explainer cards, music and sound
effects (there is no synthetic voice-over).

### The previous home screen flow: EDIT MY VIDEO (one click)

Upload video (one or more clips) → optional separate voice-over → **editing style** → language → output format →
**✨ EDIT MY VIDEO**. The server runs the Auto Reel pipeline (below) and opens the editor with the result; the
**Auto Reel** tab then lists every applied animation with **↻ try another** (per animation) and **choose again**
(all, or only the next 12 s). Advanced users start an empty project instead.

Editing styles (`assistant/auto_reel.py` `STYLES`): professional educational reel, SQL tutorial, digital marketing
explainer, Meta Ads tutorial, personal branding, business promo, storytelling, dashboard walkthrough, podcast,
AI explainer. Each sets the caption look, how many animations, zooms (off for educational styles, so the face
stays steady) and an original background-music mood at a low, ducked level.

**Explainer cards** (`fx/edu.py`, same render pipeline as the 51 effects, on the FX track, editable):
`sql-join` (two tables, matching keys light up and link, the result builds under the query; inner / left /
right / full, your own CSV tables), `ads-structure` (Campaign → Ad set → Ad), `ads-objective` (Awareness,
Traffic, Engagement, Leads, Sales), `ads-location` (country → state → city + radius, the audience bar shrinks),
`ctr-funnel`, `roas`, `metric-card` (CPM, CPC, CTR, conversion rate, CPL, ROAS formulas with your numbers) and
`ads-funnel`. The auto-editor inserts them when you talk about the topic (also English terms inside Telugu
speech, via the English-mode timing transcript). They are generic illustrations: no Meta logo or interface copy,
and nothing is ever published or spent.

**Music**: `audio/music.py` synthesises an original bed (calm, upbeat, corporate, cinematic, warm), ported from
the Meta Ads reel's underscore; it is royalty-free by construction and ducked under the voice.

**Online AI pictures** (`ai/visuals.py`, effect `ai-image`): when the computer is online, START asks an image
service for a picture of each important sentence (style-matched prompt, "no text, no logos") and animates it with
a slow camera move: a glass card under your chin in a talking video (never over your face or on top of another
animation), or full screen behind each line of a text video. Providers (`STUDIO_AI_IMAGES`, default `auto`):

| Provider | Needs | Cost | Notes |
|---|---|---|---|
| Gemini (`gemini-2.5-flash-image`, `GEMINI_IMAGE_MODEL`) | `GEMINI_API_KEY` from Google AI Studio | billed by Google beyond any free allowance | best quality |
| OpenAI (`gpt-image-1`, `OPENAI_IMAGE_MODEL`) | `OPENAI_API_KEY` | billed by OpenAI per picture | |
| Pollinations | nothing | free | about 1 picture per 45 s per network (so at most 4 per video), lower resolution, small logo |
| off | — | — | `STUDIO_AI_IMAGES=off`, or the 🌐 chip on the START screen |

`auto` picks Gemini if its key is set, else OpenAI, else the free service. Keys stay in the server's environment
(never in the browser). The sentence text is sent to the chosen service. Pictures are cached and saved in the
project (Media tab). Offline, out of quota or refused: the edit finishes without them and says why.

**AI video clips** (`ai/videos.py`): with your own key, START can also create short B-roll video clips for the
most important sentences: Google Veo through the Gemini API (`GEMINI_API_KEY`, model `GEMINI_VIDEO_MODEL`) or
OpenAI Sora (`OPENAI_API_KEY`, model `OPENAI_VIDEO_MODEL`). Both are billed per second, so clips are **off until
you switch them on** (🎬 chip on the START screen), capped at `STUDIO_AI_VIDEO_MAX` clips (default 2) of
`STUDIO_AI_VIDEO_SECONDS` (default 4 s), muted, picture-in-picture under your chin or full screen in text videos.
Generation takes minutes per clip; failures are logged and the edit finishes without them. These connections
are tested against recorded API shapes, not live (no key in the build environment).

**Reel animation library** (from `Reel animation effects library - Animations.csv`):

| Group | In the app |
|---|---|
| Entrance (14) | text titles: fade, pop, slide, rise up, drop, bounce, zoom in from large, spin, flip, wipe, blur, typewriter, letter cascade, draw on (underline); stickers: pop, bounce, slide, fade, drop, zoom, flip, spin |
| Exit (7) | fade, slide out, shrink out, zoom out past camera, fall away, dissolve, glitch out |
| Loop (9) | pulse, float, wiggle, shake, rotate, blink, glow pulse, shine sweep, scrolling ticker (titles; most also on stickers) |
| Motion graphics (11) | count up, growing bar chart, line chart draw, donut fill, table row highlight, tables joining (`sql-join`), code line reveal, flowchart build, cursor click, shape morph, logo reveal (FX library) |
| Style (7) | photo to motion (AI pictures with a slow camera move), stop motion (`stop_motion` on any effect, or say "stop motion"), whiteboard drawing, paper cut-out collage, 2D character, isometric scene (picture looks for the online AI pictures; say them in the START box), 3D object spin (`motion: spin`) |
| Timing (7) | linear, ease out, ease in, ease in and out, overshoot, spring (Timing on a title), stagger (letter cascade, checklists, bars) |

The auto-editor also places the new motion graphics: "WHERE" → table row highlight, a SQL query → code line
reveal, "steps / process" → flowchart, "click the … button" → cursor click, "45 percent" → donut fill.

**Sound effects** (`audio/sfx_library.py`, `backend/app/assets/sfx`): 24 sounds rendered with
[earshot](https://github.com/Leonxlnx/earshot) (MIT, by Leon Lin; credits in `assets/sfx/CREDITS.md`): whoosh,
swoosh, swipe, riser, glitch, pop, click, tap, tick, typing, message sent, notification, ding, error, camera
shutter, success chime, sparkle, impact, stamp, drum roll, bell, coin, cash register, boing. Auto Reel puts them
on the animations (a swoosh as a card slides in, a pop and ticks on a checklist, a stamp, a tap on Follow, a coin
on ROAS…); the Audio tab lists them all to preview and add at the playhead. Not ducked under the voice.

**Phone chat-app screen** (Explainer tab → "AI chat (phone app)"): the AI chat timing drawn like a phone chat
app: round menu buttons, a greeting and suggestion rows, a rounded input bar with ＋, microphone and voice
button, dark charcoal or black theme. Generic: no product logo or name; the greeting and placeholder are yours.
For the real Claude or ChatGPT app, screen-record it and put the recording on the overlay track.

**Effect controls**: every effect has opacity and speed; explainer cards also take x, y, size and accent colour.
The FX library is grouped into categories (animated text, 3D and floating, glassmorphism, UI and dashboards,
camera moves, SQL explainers, marketing and ads, data visualisation, …).

What is **not** included: generation with Gemini / OpenAI image or video APIs (not verifiable from the build
environment and paid per call; the local cards cover the SQL and marketing examples for free), PDF and reference-
video inputs, and Remotion (the app's Pillow + FFmpeg engine already renders these cards; adding Remotion would add
a second browser-based renderer).

### 0. Auto Reel (the first tab): video in, Reel out

1. Choose your **video**. Optional: a **separate voice recording** (file, or **🎙 Record my voice now** in the
   browser), your **script** (exact caption text, Telugu or English) and an **instruction**, typed or spoken
   with **🎤 Speak instruction** (Whisper writes it down in English, from English or Telugu speech).
2. Pick caption style, language, how many animations (none / few / some / lots) and whether to cut pauses.
3. **✨ Make my Reel**: 9:16, pauses removed, Reel voice chain, natural enhance (no face changes), captions,
   punch-in zooms, smooth cuts, −14 LUFS, and animations from the FX library placed by what you say:

| You say | Animation |
|---|---|
| “first … second … third …” | checklist card that ticks each step as you say it (`todo`) |
| a number: “10K”, “50 percent”, “2 million” | glass card with the number counting up (`liquid-glass-graph`) |
| “3x”, “10x” | selection box around the multiplier (`select-resize`) |
| “don't”, “never”, “mistake”, “avoid” | red stamp (`reject-stamp`) |
| “follow” near the end | Follow button that flips to Following (`tap`) |
| “comment …” near the end | comment box typing your word (`comment-box`) |
| your highlighted key words | big word behind you, glowing word, or a quick punch-in |

Effects never overlap and keep a minimum gap set by the amount. A separate voice recording replaces the video's
sound (a shorter video loops to its length). Everything stays editable on the timeline. The microphone works at
`http://localhost:8000` or on https (browser rule). Rule-based, no paid AI needed; the instruction uses the
assistant (offline planner, or Claude with `ANTHROPIC_API_KEY`). Tests: `tests/test_auto_reel.py`,
`frontend/e2e/autoreel.e2e.mjs`.

### 1. Editing

| Feature | How it works | Library | Local/API | Limitations |
|---|---|---|---|---|
| Import | Upload, then `ffprobe` (rotation-aware), a ≤1280 px H.264 proxy, a thumbnail sprite and waveform peaks | FFmpeg | Local | Large files take a while to upload and transcode; a progress bar shows it |
| Trim, split, delete, duplicate, reorder, merge | Edits the project JSON. Main track is magnetic (clips butt together); drag edges to trim; `S` splits; drag to reorder | React | Local | No ripple editing on the free tracks |
| Remove pauses / silences | RMS energy per 20 ms with an adaptive threshold (10th/90th percentile). Quiet stretches ≥0.45 s are cut, keeping 0.1 s padding | NumPy, FFmpeg decode | Local | Works on loudness, so steady loud background noise can hide pauses. Use voice cleanup first |
| Transitions | 19 FFmpeg `xfade` types plus `acrossfade`. "Smart" mode uses the chosen type between scenes and a 0.12 s dissolve on jump cuts | FFmpeg | Local | Shown as cuts in live playback; exact when paused or exported |
| Speed | `setpts` + `atempo` chain (pitch preserved), 0.25–4× | FFmpeg | Local | No speed ramps (constant speed per clip) |
| Crop, resize, rotate, flip, reposition | Crop → 90° turns → fine rotation → fill / fit / custom scale and position | FFmpeg | Local | — |
| 9:16, 16:9, 1:1, 4:5 | Canvas presets. "Fit" clips get a blurred-video or colour background | FFmpeg | Local | — |
| Overlay / B-roll / picture-in-picture | Second video track composited with `overlay` (custom scale and position, optional chroma key) | FFmpeg | Local | One overlay layer |
| Undo/redo, autosave | Snapshot history (120 steps; slider drags merge into one step) and debounced save | React | Local | History is per browser session |

### 2. AI enhancement (natural, no face or body changes)

| Feature | How it works | Library / model | Local/API | Limitations |
|---|---|---|---|---|
| Auto colour and light | Samples 16 frames: per-channel black/white points (levels), grey-world white balance, low-light and denoise suggestions | OpenCV, NumPy → FFmpeg `colorlevels` | Local | Statistics per clip, not per shot. Very stylised footage can be over-corrected; the toggle undoes it |
| Brightness, contrast, highlights, shadows, temperature, tint, saturation | `eq`, `curves`, `colortemperature`, `colorbalance` | FFmpeg | Local | — |
| Natural skin tone | Small saturation and hue pull on reds/yellows only | FFmpeg `huesaturation` | Local | Not face-aware: other skin-coloured objects are affected slightly |
| Denoise, sharpen, low-light | `hqdn3d`, contrast-adaptive sharpen `cas`, exposure lift | FFmpeg | Local | Classical filters, not neural |
| DSLR, cinematic and other looks | 33³ 3D LUTs generated locally (S-curve, highlight roll-off, split toning) with a skin-tone protection mask, applied with `lut3d` | NumPy, FFmpeg | Local | Looks are fixed recipes with an intensity slider, not learned from reference images |
| Stabilise | Two-pass vid.stab (detect, then transform with optimal zoom), cached per clip | FFmpeg libvidstab | Local | Strong shake causes some zoom-in. Processing is about real time |
| Straighten tilt | Strong scene lines (Canny + Hough) give the camera roll. The eye line from face landmarks is the fallback. Rotation auto-zooms so no corners show | OpenCV, YuNet face detector | Local | Needs straight lines (walls, doors) or a visible face. Very dark scenes may not be detected |
| Posture and framing | Face track (4 fps) → crop and zoom so your eyes sit at about 38% of the height, centred | YuNet (OpenCV) | Local | Only straightens and reframes. It never warps the body or changes proportions, by design |

### 3. Animated captions

| Feature | How it works | Library / model | Local/API | Limitations |
|---|---|---|---|---|
| Auto captions | Whisper with word timestamps and VAD. Words are stored in source time, so cuts and speed changes stay in sync | faster-whisper (CTranslate2) | Local (model downloads once) | `small` is fast but weaker on Telugu. Use `medium`/`large-v3` for Telugu (slower on CPU) |
| English + Telugu | Language auto-detect or forced. Telugu renders with Noto Sans Telugu (complex shaping via libass/HarfBuzz) | Whisper, libass | Local | Telugu accuracy depends on the model size and audio quality |
| Word-by-word, karaoke, pop, bounce, slide, fade, typewriter | Per-word ASS events with `\t` animation tags and `\kf` karaoke sweeps | libass via FFmpeg `ass` | Local | — |
| Keyword highlight | Score = meaning (stop-words in EN/TE, rarity, numbers) + vocal emphasis (loudness vs neighbours) | NumPy | Local | Heuristic, not a language model. Click ★ in the transcript to change picks |
| Manual correction | Transcript editor: edit text, toggle highlight, delete words. Low-confidence words are underlined | React | Local | Re-transcribing replaces manual edits |
| Styling | 8 presets (creator, karaoke, bounce, pill, minimal, subtitle, neon, typewriter) plus font, size, colours, outline, shadow, box/pill background, position, words per line | libass | Local | 9 bundled fonts (OFL) |

### 4. Text and motion graphics

| Feature | How it works | Local/API | Limitations |
|---|---|---|---|
| Titles, lower thirds, pop-ups, callouts, intro and outro cards | ASS vector shapes and text with in/out animations (pop, bounce, slide, fade, zoom, typewriter), direction, speed, duration and emphasis (pulse, float, wiggle) | Local | Text graphics are approximate in live playback and exact when paused |
| Floating keywords above your head | The face track gives the head top. The text is placed above it and averaged over its time on screen | Local | Follows the average head position during each keyword, not frame by frame |
| Arrows, pointers, stickers | 14 vector shapes drawn as ASS paths (arrow, pointer, star, burst, heart, check, bell…) with pop, bounce, slide, spin, pulse and point animations | Local | Vector shapes only, no animated GIF or Lottie import |
| Zoom in/out, punch-ins, shake, flash | `perspective` with per-frame expressions on enable windows; `eq` flash | Local | — |

### 5. Audio

| Feature | How it works | Library | Local/API | Limitations |
|---|---|---|---|---|
| AI noise cancellation | RNNoise neural denoiser (`arnndn`) | FFmpeg + RNNoise model (`setup.sh --rnnoise`) | Local | Without the model, "AI" falls back to strong spectral denoise |
| Background noise removal | Spectral (`afftdn`) and non-local-means (`anlmdn`) denoise, plus a high-pass filter | FFmpeg | Local | Strong settings can sound slightly processed |
| Echo / reverb reduction | Downward expander on room tails plus a low-mid dip | FFmpeg | Local | **Not neural de-reverb.** Helps mild room echo; heavy reverb remains |
| Voice clarity, EQ, de-esser, compressor | Presence/air lift and mud cut, 5-band EQ, `deesser`, `acompressor` | FFmpeg | Local | Timbre and pitch are never changed |
| Loudness normalisation | Two-pass EBU R128 `loudnorm` to −14 LUFS (adjustable), −1 dBTP | FFmpeg | Local | — |
| Background music, ducking, fades | Music track with fades. `sidechaincompress` dips music under speech | FFmpeg | Local | No built-in music library: bring your own tracks |

### 6. Background and VFX (all optional; your background is never removed automatically)

| Feature | How it works | Library / model | Local/API | Limitations |
|---|---|---|---|---|
| Background blur (portrait look) | Per-frame person mask → guided-filter edge refinement → temporal smoothing → blurred background composite. Your pixels are untouched | MediaPipe Selfie Segmenter | Local | Processing takes about 1–3× real time on CPU (cached). Hair edges are soft |
| Replace with colour or image | Same mask, composited over a colour or image | MediaPipe | Local | As above |
| Dim background (soft spotlight) | Same mask. The background is darkened and slightly softened | MediaPipe | Local | As above |
| Green screen | `chromakey` + despill over a colour or image, or transparent on the overlay track | FFmpeg | Local | Needs evenly lit green or blue |
| Glow, vignette, film grain | `gblur` + screen blend, `vignette`, `noise` | FFmpeg | Local | — |

### 7. AI assistant

You type an instruction, for example "Make my video look professional" or "Add animated Telugu
captions and highlight important words above my head". The planner turns it into a list of the
same operations the buttons use (`remove_silences`, `add_captions`, `straighten`, `reframe`,
`set_look`, `audio_preset`, `add_transitions`…). The server then runs them as one job. The plan
is shown before or while it runs, and Ctrl+Z undoes all of it.

- **Offline planner (default):** keyword and regex understanding of the common requests,
  including all the examples in this README. Local.
- **Claude planner:** used when `ANTHROPIC_API_KEY` is set. Only the instruction and a short
  project summary (clip count, duration, settings; no media) are sent to the Anthropic API.
  Structured output is validated against the operation list. On any error it falls back to the
  offline planner.
- **Limitation:** the assistant can only do what the operations can do. It doesn't generate
  footage, music or new visuals.

### 8. Timeline

Seven tracks: Video (magnetic), Overlay, Music, Captions, Text, Stickers and Effects. You get
drag-and-drop from the media bin, move, trim, snapping, zoom (slider or Ctrl+wheel), playhead
scrubbing, thumbnails and waveforms, and per-track mute, hide and lock. Shortcuts: Space,
S, Del, Ctrl+D, Ctrl+Z, Ctrl+Shift+Z, ←/→ (Shift for 1 s), Home/End.

### 9. Export

| | |
|---|---|
| Presets | Instagram Reel 1080×1920 30 fps · YouTube Shorts 1080×1920 60 fps · YouTube 1920×1080 · Square 1080×1080 · Custom |
| Resolution | 720p, 1080p. 4K only when the source is at least 1440p (upscaling is refused) |
| Format | MP4, H.264 High, BT.709 tags, AAC 320 kbps 48 kHz, faststart |
| Encoder | NVENC, Quick Sync or VideoToolbox when the machine has them (detected by a test encode), otherwise libx264. Falls back to the CPU if the GPU encode fails |

### 10. SQL Interview Reel template (the "Explainer" tab, screen "SQL Workbench")

The complete workflow from the GROUP BY / JOIN Reels, as one template. You give it one
continuous take, your script, the interview question, example tables (CSV) and the SQL query.
It builds a 1080×1920 Reel: your face untouched in the top 40%, and a MySQL-Workbench-style
screen in the bottom 60%, edge to edge.

| Step | How it works | Library | Local/API | Limitations |
|---|---|---|---|---|
| Captions from your script | Whisper transcribes in **English mode only for timing** (it recognises the English and SQL words inside Telugu-English speech). Each script line is matched to its stretch of speech by dynamic programming over shared words, expected length and pauses. Captions are split into ≤2-line phrases: Inter weight 900, 58 px, white with a soft shadow, SQL keywords in amber, Telugu in Noto Sans Telugu Black | faster-whisper, libass | Local | Lines that the alignment can't place are treated as unspoken. Use ⊘/↺ in the script list to fix a line |
| Unspoken lines | Script lines not found in the speech (or tagged `[card]`) become on-screen text: the opening line goes on the question card, the last becomes an end card | — | Local | — |
| Retakes and slips | Repeated phrases (restarted sentences), stretched words, pauses over 1.2 s mid-sentence. Each comes with a suggested cut | NumPy | Local | Suggestions only. You decide and click "Cut" |
| Face in the top panel | Face measured every 0.25 s; the clip covers the top band framed on the face (fully visible, chin clear). Resize only (lanczos), with no grade, denoise or sharpening | OpenCV YuNet, FFmpeg | Local | — |
| Workbench screen | Drawn in code, not a screen recording: window, toolbar, editor, result grid and Action Output log. The question card is visible from frame 0, so it becomes the thumbnail. Tables appear when named, and columns are highlighted when spoken. The query is typed word by word as you say it, keywords in amber. During explanations the Workbench grows to 65%, with highlight boxes and short labels. Then the cursor clicks Execute and result rows appear one by one, followed by the challenge card | Pillow + raqm, FFmpeg overlay | Local | Pause the preview to see it, or use "▶ Exact preview". Live playback shows a placeholder |
| Real results | The query runs on your example tables in an in-memory SQLite database. The grid shows its actual output, and errors show as errors | Python sqlite3 | Local | MySQL-only functions that SQLite lacks will show an error. Use standard SQL |
| Outro | On "comment your answer" (or the `[outro]` line) the Workbench slides away, your face goes full screen with a slow push-in, and the follow card appears | FFmpeg | Local | — |
| Voice and mastering | High-pass 80 Hz → light noise reduction → gentle expander → +1.5 dB @ 200 Hz → −1.5 dB @ 380 Hz → +2 dB @ 3.2 kHz → −1.2 dB @ 7.2 kHz → 2.5:1 compression, then two-pass −14 LUFS / −1 dBTP. No music | FFmpeg | Local | — |
| Cover and final checks | Frame 0 is saved as a cover JPG and embedded in the MP4. Every export is then checked on the file itself: true aspect, no black bars (every 0.5 s), loudness and true peak, duration, face colour against the original, captions shown during speech, captions not over 2 lines and not over the face. You also get an editable Instagram caption draft | FFmpeg, NumPy | Local | The checks measure the file. Fix anything flagged and export again |
| Review stills | Exact frames at every scene change and caption, as one contact sheet. Media → "Frames" shows a contact sheet of the source clip | Pillow | Local | — |

**Extras (section 4 of the tab).** Everything else in the editor can be added to a SQL Reel. These are on by
default:
- noise removal (AI RNNoise, or off, light or strong) and optional echo reduction, inside the Reel voice chain;
- word-by-word "pop" captions (any caption style and animation can be chosen);
- the explained keywords ("GROUP BY", "SUM", …) floating above your head as you explain them;
- punch-in zooms on your face on emphasised words;
- an arrow pointing at the result grid;
- short dissolves on cuts;
- sound effects: a keyboard click for each typed character, the Execute click and a soft tick per result row.

The sound effects are generated in code and mixed under your voice before loudness normalisation.

Video denoise, colour looks and background blur are available but **off by default**, because that
workflow found they made the face look unnatural. Turn everything off to get the workflow exactly as
in the PDF.

Event times are stored in recording time, so they stay in sync if you trim later. The "Timing"
list lets you jump to each event and move it to the playhead.

### 11. FX library: the 51 effects from claude-video-effects

All 51 effects from [claude-video-effects](https://github.com/Saijyothi916/claude-effects-and-animations), plus their named looks
(glitter spotlight, editorial cover star, bento liquid-glass graph), are in the **✺ FX library** tab. They go on their own
**FX** timeline track.

Examples include orbit, spotlight, backdrop word, glass widgets, timeline, checklist, headline wall, comment box, phone fan,
liquid glass graph, match-cut, iPhone toggles, LED sign, over-the-shoulder zoom, iMessage pop-ups, place-in-grid and tier
list. Each effect's text and options are in the right panel. The assistant understands them too, e.g. "add glitter
spotlight with "SQL" when I say data".

| | |
|---|---|
| How it works | The effects engine (by Vibha Ramprakash, MIT) is bundled in `backend/app/fx/`. For each effect window the app renders your edited picture, then the engine tracks your face (YuNet) and outline (MediaPipe) and draws the effect, so graphics can sit behind your head. The result is laid under captions, text, stickers and the Workbench. Windows are cached |
| Local/API | Local |
| Limitations | Live playback shows a placeholder; pause (exact frame) or use "▶ Exact preview". The first frame of a new effect takes a few seconds (it renders that window), then it is cached. Effects are starter versions: some show sample text (e.g. "ONE CLIP. 22 EFFECTS.") until you set your own. Image effects (orbit, fan-build, place-in-grid…) use frames from your video unless you give a folder of images |

The `animations/` and `video-editor/` folders of that repository are not included. They are Claude Code skills where
Claude writes each animation scene (three.js/Node) or drives the edit, so they don't work as one-click effects on footage.

### 12. Instagram caption styles (21) and animations (13)

Caption presets: creator, hype (green spoken word), beast and one-word (one huge word), bounce, pill, yellow-box
(black text on a yellow box), hollow (outline, the spoken word fills in), clean-box, elegant (serif), handwritten, comic,
shake, neon, pink-glow, karaoke, minimal, subtitle, typewriter, telugu-pop and sqlreel. Animations: pop, bounce, zoom,
drop, tilted pop, shake, blur-in, slide, fade, word-by-word, karaoke fill, typewriter, phrase. Every style's font, colours,
outline, glow, hollow letters, box and position can be changed in the Captions tab. All are drawn by libass, locally.

### 13. Animation clips (no footage)

The **▶ Animations** tab makes short 1080×1920 clips from the 8 template animations of claude-animation-skills (by Artem
Novitckii, MIT): growth graph, 3D map route, 3D exploded view, minimal steps, branching tree, flat-vector space scene,
low-poly scene and voxel build. Fill in the words and numbers. The template is rendered by HyperFrames in a headless
Chrome, then the clip is added to your media and timeline.

| | |
|---|---|
| Local/API | Local. Needs Node.js (included in the Docker image; `setup.sh` installs the libraries) |
| Limitations | 2D animations take ~10 s. 3D scenes (map route, exploded view, low-poly, voxel) render WebGL on the CPU without a GPU: 2–4 minutes. The scenes are fixed designs: you change the words, numbers and colours, not the 3D models. The stick-figure and 3D-film skills of that repository are not included: Claude writes each of those scenes as code |

### 14. Explainer screens: AI chat, marketing dashboard, ads manager (the "Explainer" tab)

The same face-on-top split layout as the SQL Reel, with another animated screen below. Pick it under
**Screen below your face**; everything is timed from your speech (Whisper word times):

- **AI chat**: a generic assistant chat. Your prompt is typed while you say it, Send, the answer streams in,
  and the answer's phrases you say on camera light up. You write the answer (or paste a real one): the app
  does not call any AI service for it.
- **Marketing dashboard**: up to 4 KPI tiles (`label | value | change`) count up when you say their label, a
  line chart and a bar chart draw in when mentioned, later mentions box them, then an insight strip.
- **Ads manager**: up to 4 campaign rows (`name | budget | results | cost per result | on/off`) slide in and
  switch on when you name them, "budget" / "results" / "cost" box those columns, an ad preview card, and
  saying "publish" presses Publish ("Published N campaigns · in review").

These are generic looks drawn by the app (Pillow, like the Workbench). They are deliberately **not** copies of
any real product's interface, logo or name (no Meta/ChatGPT/Google branding), so they are safe to post.
Typing, click and row sounds, captions, extras, challenge and follow cards work as in the SQL Reel. Tests:
`tests/test_screens.py`.

## Tests

```bash
cd backend && python3 -m pytest tests -q       # unit, media and API tests (real renders)
./run.sh &                               # then, with Playwright installed:
cd frontend && node e2e/editor.e2e.mjs         # browser end-to-end test
cd frontend && node e2e/sqlreel.e2e.mjs        # SQL Reel template, end to end in the browser
```

The pytest suite generates its own footage with FFmpeg and espeak-ng: a real face, tilted 4°,
off-centre, with synthetic speech, long pauses and hiss. On that footage it checks that:

- ingest produces its outputs;
- pause removal shortens the video and captions stay in sync;
- Whisper recognises the script;
- every caption preset and every text, sticker and Telugu graphic draws pixels;
- tilt is measured within ±1° and reframing centres the face;
- chroma key and the segmentation bakes (blur, dim) and stabilisation work;
- every voice preset renders and loudness lands at −14 LUFS;
- every export preset has the right size, fps and duration;
- all 19 transitions compile, and transitions, speed, overlays and effects together keep exact timing;
- the planner understands each example instruction;
- on a generated Telugu-English SQL explainer, the SQL Reel template matches the script to the speech,
  times the Workbench events in order, keeps the face panel clear, and exports with all final checks passing;
- the HTTP API works end to end;
- every one of the 51 effects and 3 looks visibly changes the picture, effects on the FX track appear in exact frames and
  exports only inside their window, and the assistant adds effects by name.

The browser test drives the real UI: it creates a project, imports a clip, checks playback,
splits and undoes, runs the assistant, adds a title and exports a 1080×1920 MP4.

## Known limitations (summary)

- The live preview is approximate while playing. Pause to see the exact frame.
- Rendering and Whisper run on the CPU unless CUDA (Whisper) or a GPU encoder is present.
  Segmentation and stabilisation are always CPU and are cached per clip.
- Echo reduction is classical DSP, not a neural de-reverb.
- "Posture" means straightening and reframing only; bodies and faces are never reshaped.
- Single user, local only: no cloud sync or collaboration.
- SQL Reel: the Workbench is drawn on the server, so live playback shows a placeholder for it (pause or use
  "▶ Exact preview"). Keyword timing relies on English-mode recognition plus your script, so a word that is
  neither recognised nor in the script falls back to a sensible default time; adjust it in the Timing list.
