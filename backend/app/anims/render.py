"""Animation clips with no footage, from the 8 template animations of claude-animation-skills
(by Artem Novitckii, MIT, see LICENSE in this folder): a growth graph, a 3D map route, an
exploded-view breakdown, minimal line art, a branching tree, a flat-vector space scene, a
low-poly scene and a voxel build.

Each template is an HTML page animated with GSAP (and three.js for the 3D ones). The spec you
fill in the form is written into the page, and HyperFrames renders it frame by frame in a
headless Chrome to a 1080x1920, 30 fps MP4, which is then imported like any other media.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE / "kit"
HYPERFRAMES = "hyperframes@0.8.34"

T = lambda key, label, default="", **kw: {"key": key, "label": label, "type": "text", "default": default, **kw}  # noqa: E731
LINES = lambda lo, hi, default, help="": {"key": "lines", "label": "Lines", "type": "lines", "min": lo, "max": hi,  # noqa: E731
                                          "default": default, "help": help}
HOLD = {"key": "hold", "label": "Extra seconds at the end", "type": "number", "default": 0, "min": 0, "max": 5}

ANIMATIONS: dict[str, dict] = {
    "graph": {
        "label": "Growth graph", "three": False, "duration": lambda s: 4.0,
        "desc": "A smooth line draws itself while one big number counts up with its tip (black on white, or white on black).",
        "fields": [T("label", "Label", "Followers"),
                   {"key": "values", "label": "Values (comma separated)", "type": "numbers",
                    "default": [1.2, 2.1, 3.4, 5, 9, 24, 51, 78, 100], "help": "2 or more numbers, 0 or above"},
                   {"key": "labels", "label": "Axis labels (comma separated)", "type": "strings",
                    "default": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep"]},
                   {"key": "final", "label": "Final number", "type": "number", "default": 100000,
                    "help": "what the count lands on"},
                   T("prefix", "Prefix (e.g. $)"), T("suffix", "Suffix (e.g. % or K)"),
                   {"key": "decimals", "label": "Decimals", "type": "int", "default": 0, "min": 0, "max": 3},
                   {"key": "dark", "label": "White on black", "type": "bool", "default": False}, HOLD]},
    "map-route": {
        "label": "3D map route", "three": True, "duration": lambda s: 4.0,
        "desc": "A white 3D city, a route that draws itself while the camera follows, a pin drop, an ETA that counts down and a destination card.",
        "fields": [T("destination", "Destination", "Iron Yard Gym", required=True),
                   {"key": "minutes", "label": "Minutes", "type": "number", "default": 9, "required": True},
                   {"key": "distance", "label": "Distance", "type": "number", "default": 2.8, "required": True},
                   {"key": "unit", "label": "Unit", "type": "select", "options": ["km", "mi"], "default": "km"},
                   {"key": "places", "label": "5 map labels (comma separated, decoration)", "type": "strings",
                    "default": ["North Quay", "Botanic Gardens", "Market Hall", "Elm Park", "The Canal"]},
                   {"key": "accent", "label": "Route colour", "type": "color", "default": "#2f7cf6"},
                   {"key": "seed", "label": "Layout (any number)", "type": "int", "default": 7}, HOLD]},
    "breakdown": {
        "label": "3D exploded view", "three": True, "duration": lambda s: 4.2,
        "desc": "A phone comes apart layer by layer and every part gets a leader line and a label.",
        "fields": [T("title", "Title", "Phone"), T("subtitle", "Subtitle", "Exploded view"),
                   {"key": "labels", "label": "6 parts, top layer first (Name :: note)", "type": "pairs", "count": 6,
                    "default": [["Cover glass", "toughened · 0.6 mm"], ["OLED display", "6.3 in · 120 Hz"],
                                ["Titanium frame", "grade 5 · 7.8 mm"], ["Logic board", "3 nm chip · 8 GB"],
                                ["Battery", "3,582 mAh"], ["Back glass", "matte · magnet ring"]]},
                   T("time", "Lock-screen time", "9:41"), T("date", "Lock-screen date", "Saturday 1 November"),
                   {"key": "accent", "label": "Accent", "type": "color", "default": "#F08A5D"}, HOLD]},
    "minimalistic-graphics": {
        "label": "Minimal steps (line art)", "three": False,
        "duration": lambda s: (.42 + min(.5, max(.3, 1.6 / (s["steps"] - 1))) * (s["steps"] - 2) + .58) + 1.6,
        "desc": "Black-and-white line art: hairline steps rise and a white dot hops up them, with one quiet line of text.",
        "fields": [LINES(1, 2, ["every step feels small.", "until you look back."], "line two appears at the top"),
                   {"key": "steps", "label": "Steps", "type": "int", "default": 5, "min": 3, "max": 7},
                   {"key": "light", "label": "Black on white", "type": "bool", "default": False}, HOLD]},
    "dan-koe": {
        "label": "Branching tree (line art)", "three": False,
        "duration": lambda s: (.3 + (s["depth"] - 1) * .25 + .27) + 1.43,
        "desc": "One dot grows into a hairline tree that splits in two at every step, and the tips light up.",
        "fields": [LINES(1, 2, ["one choice.", "then the next."]),
                   {"key": "depth", "label": "Levels", "type": "int", "default": 9, "min": 6, "max": 10},
                   {"key": "seed", "label": "Shape (any number)", "type": "int", "default": 5},
                   {"key": "light", "label": "Black on white", "type": "bool", "default": False}, HOLD]},
    "kurzgesagt": {
        "label": "Flat-vector space scene", "three": False, "duration": lambda s: 4.0,
        "desc": "Glowing planets with a dark crescent, twinkling stars and bright label tags (every planet between Earth and the Moon).",
        "fields": [LINES(1, 3, ["Could every planet fit", "between Earth and the Moon?", "At its farthest, yes."],
                         "the third line shows at the payoff"),
                   T("tag", "Tag at the payoff", "They all fit"), HOLD]},
    "low-poly": {
        "label": "Low-poly 3D scene", "three": True, "duration": lambda s: 4.8,
        "desc": "PS1-era low-poly 3D: a dog waits on a station platform, a train comes and goes, and he is still there.",
        "fields": [LINES(1, 2, ["he waited every day", "for almost 10 years"]),
                   T("sign", "Station sign", "SHIBUYA", pattern=r"[A-Za-z0-9 .\-]{0,20}"),
                   T("prev", "Previous station", "EBISU", pattern=r"[A-Za-z0-9 .\-]{0,9}"),
                   T("next", "Next station", "HARAJUKU", pattern=r"[A-Za-z0-9 .\-]{0,9}"),
                   {"key": "snow", "label": "Snow after the train (time has passed)", "type": "bool", "default": True}, HOLD]},
    "minecraft": {
        "label": "Voxel block build", "three": True, "duration": lambda s: 4.0,
        "desc": "A cottage builds itself block by block on a grassy hill; the chimney slams in and the windows light up.",
        "fields": [LINES(1, 2, ["block by block", "home."], "line one under ~17 characters, line two under ~9"), HOLD]},
}


def catalog() -> list[dict]:
    return [{"kind": k, "label": a["label"], "desc": a["desc"], "three": a["three"],
             "fields": [{kk: vv for kk, vv in f.items()} for f in a["fields"]]} for k, a in ANIMATIONS.items()]


def available() -> tuple[bool, str]:
    """Can this machine render animations? (Node + the kit's libraries.)"""
    if not shutil.which("node") or not (shutil.which("hyperframes") or shutil.which("npx")):
        return False, "Node.js is not installed (needed for animations)"
    if not (KIT / "node_modules" / "gsap" / "dist" / "gsap.min.js").is_file():
        return False, "Animation libraries missing: run setup.sh (npm install in backend/app/anims/kit)"
    return True, ""


def validate(kind: str, raw: dict) -> dict:
    """Form values → a spec the template accepts (same rules as the original builders)."""
    if kind not in ANIMATIONS:
        raise ValueError(f"Unknown animation {kind!r}")
    spec: dict = {}
    for f in ANIMATIONS[kind]["fields"]:
        k, t = f["key"], f["type"]
        v = raw.get(k, f.get("default"))
        if t in ("number", "int"):
            if v in (None, ""):
                if f.get("required"):
                    raise ValueError(f"{f['label']} is required")
                v = f.get("default")
            v = int(v) if t == "int" else float(v)
            if "min" in f and v < f["min"] or "max" in f and v > f["max"]:
                raise ValueError(f"{f['label']} must be between {f['min']} and {f['max']}")
        elif t == "numbers":
            v = [float(x) for x in (v.split(",") if isinstance(v, str) else v) if str(x).strip() != ""]
            if len(v) < 2 or min(v) < 0 or max(v) <= 0:
                raise ValueError(f"{f['label']}: 2 or more numbers, 0 or above, at least one above 0")
        elif t == "strings":
            v = [x.strip() for x in (v.split(",") if isinstance(v, str) else v)]
        elif t == "lines":
            v = [x for x in ((v.split("\n") if isinstance(v, str) else v)) if str(x).strip()]
            if not f["min"] <= len(v) <= f["max"]:
                raise ValueError(f"{f['label']}: {f['min']} to {f['max']} lines")
        elif t == "pairs":
            rows = v if isinstance(v, list) else [ln.split("::") for ln in str(v).split("\n")]
            rows = [[str(a).strip() for a in (r if isinstance(r, list) else [r])][:2] for r in rows]
            rows = (rows + [["", ""]] * f["count"])[: f["count"]]
            v = [r + [""] * (2 - len(r)) for r in rows]
        elif t == "color":
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(v or "")):
                raise ValueError(f"{f['label']} must be a colour like #2f7cf6")
        elif t == "bool":
            v = bool(v)
        elif t == "select":
            if v not in f["options"]:
                raise ValueError(f"{f['label']}: one of {', '.join(f['options'])}")
        else:
            v = str(v or "").strip()
            if f.get("required") and not v:
                raise ValueError(f"{f['label']} is required")
            if f.get("pattern") and not re.fullmatch(f["pattern"], v):
                raise ValueError(f"{f['label']}: letters, digits, spaces, dots and dashes only (short)")
        spec[k] = v
    if kind == "map-route":
        spec["places"] = (list(spec["places"]) + [""] * 5)[:5]
    return spec


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy(src, dst)


def prepare(kind: str, spec: dict, work: Path) -> float:
    a = ANIMATIONS[kind]
    dur = float(a["duration"](spec)) + float(spec.get("hold") or 0)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    html = (HERE / "templates" / f"{kind}.html").read_text()
    data = json.dumps(spec, ensure_ascii=False).replace("</", "<\\/")
    (work / "index.html").write_text(html.replace("__SPEC__", data).replace("__DURATION__", f"{dur:.3f}"))
    for f in (KIT / "fonts").glob("*.woff2"):
        _link(f, work / "fonts" / f.name)
    _link(KIT / "node_modules" / "gsap" / "dist" / "gsap.min.js", work / "vendor" / "gsap.min.js")
    if a["three"]:
        t = KIT / "node_modules" / "three"
        _link(t / "build" / "three.module.js", work / "vendor" / "three" / "three.module.js")
        _link(t / "examples" / "jsm" / "environments" / "RoomEnvironment.js",
              work / "vendor" / "three" / "addons" / "environments" / "RoomEnvironment.js")
    return dur


def render(kind: str, raw: dict, cache: Path, job=None) -> tuple[Path, dict]:
    """Render (cached by spec) and return (mp4 path, spec)."""
    ok, why = available()
    if not ok:
        raise RuntimeError(why)
    spec = validate(kind, raw)
    key = hashlib.sha1(json.dumps([kind, spec, (HERE / "templates" / f"{kind}.html").stat().st_mtime_ns],
                                  sort_keys=True).encode()).hexdigest()[:14]
    out = cache / "anims" / f"{kind}_{key}.mp4"
    if out.is_file():
        return out, spec
    work = cache / "anims" / f".work_{key}"
    if job is not None:
        job.update(0.05, f"Preparing the {ANIMATIONS[kind]['label']} animation")
    prepare(kind, spec, work)
    cmd = ["hyperframes"] if shutil.which("hyperframes") else ["npx", "--yes", HYPERFRAMES]
    if job is not None:
        job.update(0.15, "Rendering in a headless browser (about 10–40 s)")
    tmp = out.with_suffix(".part.mp4")
    r = subprocess.run([*cmd, "render", str(work), "-o", str(tmp), "--fps", "30", "-q", "high"],
                       capture_output=True, text=True, timeout=900)
    if not tmp.is_file():
        raise RuntimeError("Animation render failed: " + (r.stderr or r.stdout)[-1500:])
    tmp.replace(out)
    shutil.rmtree(work, ignore_errors=True)
    return out, spec
