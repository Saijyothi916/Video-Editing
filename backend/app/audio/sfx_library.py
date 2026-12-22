"""Bundled sound effects (rendered with earshot, see assets/sfx/CREDITS.md) and placing them on the timeline."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from .. import storage
from ..schema import DEFAULT_AUDIO_CLIP, _merge_item, uid

DIR = Path(__file__).resolve().parent.parent / "assets" / "sfx"

SFX = {  # name: (label, category, default volume)
    "whoosh": ("Whoosh", "Transitions", 0.45), "swoosh": ("Soft swoosh", "Transitions", 0.5),
    "swipe": ("Swipe", "Transitions", 0.5), "riser": ("Riser", "Transitions", 0.4),
    "glitch": ("Glitch", "Transitions", 0.45),
    "pop": ("Pop", "Interface", 0.55), "click": ("Click", "Interface", 0.6), "tap": ("Tap", "Interface", 0.7),
    "tick": ("Tick", "Interface", 0.7), "typing": ("Typing", "Interface", 0.4), "message": ("Message sent", "Interface", 0.5),
    "notification": ("Notification", "Interface", 0.5), "ding": ("Ding", "Interface", 0.45), "error": ("Error", "Interface", 0.45),
    "camera": ("Camera shutter", "Interface", 0.5),
    "success": ("Success chime", "Reveal", 0.4), "sparkle": ("Sparkle", "Reveal", 0.35), "impact": ("Impact", "Reveal", 0.5),
    "stamp": ("Stamp", "Reveal", 0.55), "drumroll": ("Drum roll", "Reveal", 0.4), "bell": ("Bell", "Reveal", 0.4),
    "coin": ("Coin", "Fun", 0.45), "cash": ("Cash register", "Fun", 0.4), "boing": ("Boing", "Fun", 0.45),
}

# which sound goes with which animation (auto_reel), and the offset into the animation
FX_SOUND = {
    "todo": "pop", "checklist": "pop", "sql-join": "swoosh", "ads-structure": "swoosh", "ads-objective": "swoosh",
    "ads-location": "swoosh", "ctr-funnel": "swoosh", "roas": "coin", "metric-card": "swoosh", "ads-funnel": "swoosh",
    "liquid-glass-graph": "riser", "select-resize": "click", "reject-stamp": "stamp", "tap": "tap",
    "comment-box": "message", "backdrop-word": "impact", "spotlight": "sparkle", "lean-in": "whoosh",
}


def catalog() -> list[dict]:
    return [{"name": k, "label": v[0], "category": v[1], "volume": v[2]} for k, v in SFX.items() if (DIR / f"{k}.ogg").is_file()]


def ensure_asset(pid: str, name: str) -> dict:
    """The sound as a media asset of the project (imported once)."""
    if name not in SFX or not (DIR / f"{name}.ogg").is_file():
        raise ValueError(f"Unknown sound effect {name!r}")
    for a in storage.load_assets(pid).values():
        if a.get("sfx") == name and a.get("status") == "ready":
            return a
    from ..media.ingest import ingest
    aid = uid("m_")
    d = storage.media_dir(pid, aid)
    dst = d / f"source.ogg"
    shutil.copy(DIR / f"{name}.ogg", dst)
    storage.update_asset(pid, aid, id=aid, name=f"SFX {SFX[name][0]}.ogg", path=str(dst), status="queued", ready=False,
                         added=time.time(), sfx=name)

    class _J:
        def update(self, f, msg=None):
            pass
    return ingest(_J(), pid, aid, str(dst))


def clip(asset: dict, start: float, volume: float | None = None, auto: str | None = None) -> dict:
    name = asset.get("sfx")
    c = _merge_item(DEFAULT_AUDIO_CLIP, {"assetId": asset["id"], "start": round(max(0.0, start), 3), "in": 0.0,
                                         "out": float(asset.get("duration") or 0.5),
                                         "volume": float(volume if volume is not None else SFX.get(name, ("", "", 0.5))[2]),
                                         "fadeIn": 0.0, "fadeOut": 0.05, "duck": False, "role": "sfx"}, "a_")
    if auto:
        c["auto"] = auto
    return c
