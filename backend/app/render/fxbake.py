"""The FX track: the 51 effects from claude-video-effects (app/fx/engine.py) on the timeline.

Those effects work on finished pictures: they track your face and outline in the frames
(YuNet + MediaPipe) to put graphics behind your head, move a camera, grade the room, etc.
So each effect window is rendered in two passes and cached:

  1. the edited picture for that stretch (clips, crops, colour, zooms, overlay track; no
     captions, text or Workbench), rendered by the normal graph with `base_only=True`;
  2. the effects engine on that picture, with the plan in local seconds.

The graph then lays the result over the picture during the window, under captions, text,
stickers and the Workbench (which are drawn on top). Windows are padded by 0.4 s so the
tracker settles before the effect starts; outside the effect the frames are identical.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .. import ffutil
from ..fx import engine
from .timeline import slice_project, total_duration

PAD = 0.4
ENGINE_VERSION = hashlib.sha1(Path(engine.__file__).read_bytes() + (Path(engine.__file__).parent / "edu.py").read_bytes()
                              + Path(__file__).read_bytes()).hexdigest()[:10]


def items(project: dict) -> list[dict]:
    tr = (project.get("tracks") or {}).get("fx") or {}
    if tr.get("hidden"):
        return []
    return [x for x in tr.get("items") or [] if float(x.get("duration") or 0) > 0.05]


def segments(project: dict) -> list[tuple[float, float, list[dict]]]:
    """Merged, padded windows [(a, b, items)] covering every effect on the FX track."""
    total = total_duration(project)
    wins = sorted(((max(0.0, x["start"] - PAD), min(total, x["start"] + x["duration"] + PAD), x) for x in items(project)
                   if x["start"] < total), key=lambda w: w[0])
    out: list[list] = []
    for a, b, x in wins:
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
            out[-1][2].append(x)
        else:
            out.append([a, b, [x]])
    return [(a, b, xs) for a, b, xs in out if b - a > 0.1]


def plan_for(xs: list[dict], a: float) -> list[dict]:
    plan = []
    for x in xs:
        name = x["fx"]
        d = {"start": round(x["start"] - a, 4), "end": round(x["start"] + x["duration"] - a, 4)}
        if ":" in name:  # named look, e.g. "cover-star:editorial"
            name, look = name.split(":", 1)
            d["look"] = look
        d["fx"] = name
        if x.get("text"):
            d["text"] = x["text"]
        for k, v in (x.get("opts") or {}).items():
            if v not in (None, ""):
                d[k] = v
        # options given in timeline seconds (todo ticks, tap moment) → seconds of this baked window
        if name == "todo" and d.get("ticks"):
            d["ticks"] = "|".join(f"{float(t) - a:.3f}" for t in str(d["ticks"]).split("|") if str(t).strip())
        if name == "tap" and d.get("at") not in (None, ""):
            d["at"] = round(float(d["at"]) - a, 3)
        plan.append(d)
    return plan


def _key(project: dict, a: float, b: float, W: int, H: int, fps: int, plan: list[dict]) -> str:
    sl = slice_project(project, a, b)
    picture = {k: sl["tracks"][k] for k in ("main", "overlay", "effects")}
    assets = {c["assetId"]: (project.get("assets") or {}).get(c["assetId"], {}).get("path")
              for k in ("main", "overlay") for c in sl["tracks"][k]["clips"]}
    payload = json.dumps([picture, sl["settings"], assets, plan, W, H, fps, round(a, 3), round(b, 3), ENGINE_VERSION],
                         sort_keys=True, default=str)
    return hashlib.sha1(payload.encode()).hexdigest()[:16]


def bake_segment(project: dict, a: float, b: float, xs: list[dict], W: int, H: int, fps: int, cache: Path,
                 base_size: tuple[int, int], job=None, p0: float = 0.0, p1: float = 1.0) -> Path:
    from .graph import compile_project
    plan = plan_for(xs, a)
    out = cache / "fx" / f"seg_{_key(project, a, b, W, H, fps, plan)}.mp4"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    say = (lambda f, m=None: job.update(p0 + (p1 - p0) * f, m)) if job is not None else (lambda f, m=None: None)
    say(0.0, "Effects: rendering the picture")
    sl = slice_project(project, a, b)
    g = compile_project(sl, W, H, fps, cache, base_size=base_size, want_audio=False, base_only=True)
    base = out.with_name(out.stem + "_base.mp4")
    ffutil.run(g.args() + ["-map", f"[{g.vout}]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12",
                           "-pix_fmt", "yuv420p", "-r", str(fps), "-t", f"{b - a:.3f}", str(base)])
    tmp = out.with_name(out.stem + ".part.mp4")
    names = ", ".join(sorted({p["fx"] for p in plan}))
    engine.run(str(base), str(tmp), plan, width=min(W, H), audio=False, crf=14, max_fps=float(fps),
               on_progress=lambda f, m=None: say(0.15 + 0.85 * f, f"Effects ({names}): {m}" if m else None))
    tmp.replace(out)
    base.unlink(missing_ok=True)
    return out


def ensure(project: dict, W: int, H: int, fps: int, cache: Path, base_size: tuple[int, int], job=None,
           p0: float = 0.0, p1: float = 1.0) -> int:
    segs = segments(project)
    for i, (a, b, xs) in enumerate(segs):
        bake_segment(project, a, b, xs, W, H, fps, cache, base_size, job,
                     p0 + (p1 - p0) * i / len(segs), p0 + (p1 - p0) * (i + 1) / len(segs))
    return len(segs)
