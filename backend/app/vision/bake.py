"""Expensive per-clip processing, cached as derived files and swapped in at render time.

- Stabilisation: ffmpeg vid.stab two-pass (motion analysis, then smoothed transform with
  automatic zoom so no black borders appear).
- Background blur / replace / dim: MediaPipe Selfie Segmenter per frame, edge-aware mask
  refinement (guided filter) and temporal smoothing, then the person is composited over a
  blurred copy of the frame (or a colour/image). The person's pixels are never altered.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

from .. import ffutil, storage
from ..config import FFMPEG, SELFIE_MODEL
from ..render.graph import derived_key


def _stabilize(job, src: str, out: Path, strength: int, duration: float, p0: float, p1: float) -> None:
    trf = out.with_suffix(".trf")
    shaky = min(10, 4 + strength // 2)
    mid = p0 + (p1 - p0) * 0.4
    job.update(p0, "Stabilising: analysing motion")
    _run_in(out.parent, ["-i", src, "-vf", f"vidstabdetect=shakiness={shaky}:accuracy=15:stepsize=6:result={trf.name}",
                         "-f", "null", "-"], duration, lambda p: job.update(p0 + (mid - p0) * p))
    job.update(mid, "Stabilising: smoothing camera path")
    _run_in(out.parent, ["-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-vf",
                         f"vidstabtransform=input={trf.name}:smoothing={6 + strength * 4}:optzoom=1:zoomspeed=0.2"
                         f":interpol=bicubic,unsharp=5:5:0.4:3:3:0",
                         "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p",
                         "-c:a", "copy", out.name], duration, lambda p: job.update(mid + (p1 - mid) * p))
    trf.unlink(missing_ok=True)


def _run_in(cwd: Path, args: list[str], duration: float, cb) -> None:
    """vid.stab wants a plain relative path for its .trf file, so run inside the cache dir."""
    ffutil.run(args, duration=duration, on_progress=cb, cwd=cwd)


def _guided(I, p, r=8, eps=2e-3):
    box = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1))
    mI, mp_ = box(I), box(p)
    a = (box(I * p) - mI * mp_) / (box(I * I) - mI * mI + eps)
    b = mp_ - a * mI
    return np.clip(box(a) * I + box(b), 0, 1)


def _segment(job, src: str, out: Path, bg: dict, info: dict, bg_image: str | None, p0: float, p1: float) -> None:
    import mediapipe as mp
    from mediapipe.tasks.python import vision
    from mediapipe.tasks.python.core.base_options import BaseOptions

    w, h = int(info["width"]), int(info["height"])
    w, h = w - w % 2, h - h % 2
    fps = float(info.get("fps") or 30)
    dur = float(info.get("duration") or 1)
    seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
        base_options=BaseOptions(model_asset_path=str(SELFIE_MODEL)),
        running_mode=vision.RunningMode.VIDEO, output_confidence_masks=True, output_category_mask=False))
    dec = subprocess.Popen([FFMPEG, "-v", "error", "-nostdin", "-i", src, "-an", "-vf", f"fps={fps},scale={w}:{h}",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen([FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{w}x{h}", "-r", f"{fps}", "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a:0?",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p",
                            "-c:a", "copy", "-shortest", str(out)], stdin=subprocess.PIPE)
    replacement = None
    if bg.get("mode") == "replace":
        if bg_image:
            im = cv2.imread(bg_image)
            if im is not None:
                im = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
                s = max(w / im.shape[1], h / im.shape[0])
                im = cv2.resize(im, (int(im.shape[1] * s + 1), int(im.shape[0] * s + 1)), interpolation=cv2.INTER_AREA)
                y0, x0 = (im.shape[0] - h) // 2, (im.shape[1] - w) // 2
                replacement = im[y0:y0 + h, x0:x0 + w].astype(np.float32)
        if replacement is None:
            c = (bg.get("color") or "#101014").lstrip("#")
            rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
            replacement = np.zeros((h, w, 3), np.float32) + np.array(rgb, np.float32)
    strength = max(2, int(bg.get("blur") or 18))
    size = w * h * 3
    prev = None
    i = 0
    total = max(1, int(dur * fps))
    try:
        while True:
            buf = dec.stdout.read(size)  # type: ignore[union-attr]
            if len(buf) < size:
                break
            fr = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            small = cv2.resize(fr, (256, int(256 * h / w) // 2 * 2 or 2), interpolation=cv2.INTER_AREA)
            res = seg.segment_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(small)),
                                        int(i * 1000 / fps))
            m = res.confidence_masks[-1].numpy_view().astype(np.float32).reshape(small.shape[0], small.shape[1])
            gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
            m = _guided(gray, m, r=4)
            m = np.clip((m - 0.5) * 1.8 + 0.5, 0, 1)
            if prev is not None:
                m = 0.65 * m + 0.35 * prev
            prev = m
            mask = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
            mask = cv2.GaussianBlur(mask, (0, 0), 1.5)[..., None]
            f32 = fr.astype(np.float32)
            if replacement is not None:
                back = replacement
            elif bg.get("mode") == "dim":
                # soft "spotlight": background darkened and gently softened, person untouched
                back = cv2.GaussianBlur(fr, (0, 0), 2.0).astype(np.float32) * 0.5
            else:
                k = 4
                sm = cv2.resize(fr, (w // k, h // k), interpolation=cv2.INTER_AREA)
                sm = cv2.GaussianBlur(sm, (0, 0), strength / k * 2)
                back = cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
            outf = f32 * mask + back * (1 - mask)
            enc.stdin.write(np.clip(outf, 0, 255).astype(np.uint8).tobytes())  # type: ignore[union-attr]
            i += 1
            if i % 15 == 0:
                job.update(p0 + (p1 - p0) * min(1.0, i / total), "Separating you from the background")
    finally:
        dec.kill()
        dec.wait()
        enc.stdin.close()  # type: ignore[union-attr]
        enc.wait()
        seg.close()
    if enc.returncode != 0 or not out.is_file():
        raise RuntimeError("Background processing failed while encoding")


def bake_clip(job, pid: str, clip: dict, asset: dict, assets: dict, cache: Path, p0=0.0, p1=1.0) -> Path | None:
    key = derived_key(clip)
    if not key:
        return None
    d = cache / "derived"
    d.mkdir(exist_ok=True)
    out = d / f"{key}.mp4"
    if out.is_file():
        return out
    src = asset["path"]
    st = int(clip["enhance"].get("stabilize") or 0)
    bg = clip["background"]
    seg = bg.get("mode") in ("blur", "replace", "dim")
    tmp_st = d / f"{key}_st.mp4"
    part = out.with_suffix(".part.mp4")
    if st:
        _stabilize(job, src, tmp_st if seg else part, st, float(asset.get("duration") or 1), p0,
                   p0 + (p1 - p0) * (0.5 if seg else 1.0))
        src = str(tmp_st) if seg else src
    if seg:
        img = assets.get(bg.get("image") or "", {}).get("path") if bg.get("image") else None
        info = ffutil.probe(src)
        _segment(job, src, part, bg, info, img, p0 + (p1 - p0) * (0.5 if st else 0), p1)
        tmp_st.unlink(missing_ok=True)
    part.rename(out)
    _make_proxy(out)
    return out


def _make_proxy(path: Path) -> None:
    """720p preview version so the browser preview shows the processed clip too."""
    ffutil.run(["-i", str(path), "-vf", "scale='if(gt(iw,ih),1280,-2)':'if(gt(iw,ih),-2,1280)'",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-g", "15", "-c:a", "aac", "-b:a", "96k",
                "-movflags", "+faststart", str(path.with_name(path.stem + "_proxy.mp4"))])


def ensure_derived(job, pid: str, project: dict, cache: Path, prange: tuple[float, float]) -> list[str]:
    """Bake every clip that needs it (stabilise / background) and is not cached yet."""
    assets = project.get("assets") or storage.load_assets(pid)
    todo = []
    for c in project["tracks"]["main"]["clips"] + project["tracks"]["overlay"]["clips"]:
        key = derived_key(c)
        if key and not (cache / "derived" / f"{key}.mp4").is_file() and key not in [k for k, _ in todo]:
            todo.append((key, c))
    p0, p1 = prange
    done = []
    for i, (key, c) in enumerate(todo):
        a = assets.get(c["assetId"])
        if not a or a.get("kind") != "video":
            continue
        seg0 = p0 + (p1 - p0) * i / len(todo)
        seg1 = p0 + (p1 - p0) * (i + 1) / len(todo)
        bake_clip(job, pid, c, a, assets, cache, seg0, seg1)
        done.append(key)
    return done
