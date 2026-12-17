"""Voice processing chain (ffmpeg audio filters).

Order: high-pass → noise reduction → room-tone/reverb tail reduction (downward expander)
→ corrective + user EQ → clarity (presence/air) → de-esser → compressor → volume.
Loudness normalisation runs last on the final mix (two-pass EBU R128, see render/export.py).
None of these change pitch or formants, so the speaker's voice identity is preserved.
"""
from __future__ import annotations

from ..config import RNNOISE_MODEL, rnnoise_available
from ..ffutil import esc_filter_path, f

EQ_BANDS = [(80, "lowshelf"), (250, "peak"), (1000, "peak"), (4000, "peak"), (10000, "highshelf")]

PRESETS = {
    "studio": {"preset": None, "denoise": "ai", "dereverb": 0.45, "clarity": 0.6, "deess": True, "compress": True},
    "podcast": {"preset": None, "denoise": "strong", "dereverb": 0.3, "clarity": 0.5, "deess": True, "compress": True,
                "eq": [2, -1.5, 0, 1.5, 1]},
    "light": {"preset": None, "denoise": "light", "dereverb": 0.0, "clarity": 0.25, "deess": False, "compress": False},
    # SQL-Reel voice chain (fixed): see reel_chain()
    "reel": {"preset": "reel", "denoise": "light", "dereverb": 0.0, "clarity": 0.0, "deess": False,
             "compress": False, "eq": [0, 0, 0, 0, 0]},
    "off": {"preset": None, "denoise": "off", "dereverb": 0.0, "clarity": 0.0, "deess": False, "compress": False,
            "eq": [0, 0, 0, 0, 0]},
}


def reel_chain(v: dict) -> list[str]:
    """The SQL-Reel voice chain: high-pass 80 Hz → noise reduction → gentle expander (room
    tail) → warmth +1.5 dB @ 200 Hz → mud −1.5 dB @ 380 Hz → presence +2 dB @ 3.2 kHz →
    de-harsh −1.2 dB @ 7.2 kHz → 2.5:1 compression. (Loudness −14 LUFS / −1 dBTP is applied
    to the final mix.) Noise reduction is "light" as in that workflow by default; it can be
    turned up to strong or AI (RNNoise), and echo reduction (`dereverb`) strengthens the expander."""
    fl = ["highpass=f=80:poles=2"]
    dn = v.get("denoise", "light")
    if dn == "ai" and not rnnoise_available():
        dn = "strong"
    if dn == "ai":
        fl += [f"arnndn=m='{esc_filter_path(RNNOISE_MODEL)}':mix=0.9", "afftdn=nr=6:nf=-50:tn=1"]
    elif dn == "strong":
        fl += ["afftdn=nr=20:nf=-40:tn=1", "anlmdn=s=3:p=0.002:r=0.006:m=11"]
    elif dn == "light":
        fl.append("afftdn=nr=10:nf=-45:tn=1")
    dr = float(v.get("dereverb") or 0)
    fl.append(f"agate=threshold={f(0.015 + 0.015 * dr)}:ratio={f(1.8 + 2.5 * dr)}:range={f(max(0.08, 0.4 - 0.3 * dr))}"
              f":attack=5:release={int(140 - 60 * dr)}:knee=4")
    fl += ["equalizer=f=200:t=q:w=1.0:g=1.5", "equalizer=f=380:t=q:w=1.2:g=-1.5",
           "equalizer=f=3200:t=q:w=1.0:g=2", "equalizer=f=7200:t=q:w=1.4:g=-1.2",
           "acompressor=threshold=0.1:ratio=2.5:attack=10:release=180:makeup=1.3:knee=3"]
    if v.get("deess"):
        fl.append("deesser=i=0.3:m=0.5:f=0.5")
    vol = float(v.get("volume") if v.get("volume") is not None else 1)
    if abs(vol - 1) > 1e-3:
        fl.append(f"volume={f(vol)}")
    return fl


def voice_filters(v: dict) -> list[str]:
    if v.get("preset") == "reel":
        return reel_chain(v)
    fl: list[str] = []
    active = (v.get("denoise", "off") != "off" or float(v.get("dereverb") or 0) > 0 or
              float(v.get("clarity") or 0) > 0 or any(v.get("eq") or []) or v.get("deess") or v.get("compress"))
    if active:
        fl.append("highpass=f=75:poles=2")
    dn = v.get("denoise", "off")
    if dn == "ai" and not rnnoise_available():
        dn = "strong"
    if dn == "ai":
        fl.append(f"arnndn=m='{esc_filter_path(RNNOISE_MODEL)}':mix=0.92")
        fl.append("afftdn=nr=6:nf=-50:tn=1")
    elif dn == "strong":
        fl.append("afftdn=nr=22:nf=-38:tn=1")
        fl.append("anlmdn=s=4:p=0.002:r=0.006:m=11")
    elif dn == "light":
        fl.append("afftdn=nr=10:nf=-45:tn=1")
    dr = float(v.get("dereverb") or 0)
    if dr > 0:
        # Downward expansion pulls decaying room tails toward silence between syllables,
        # and a low-mid dip reduces boxy room build-up. (Not a neural dereverb model.)
        fl.append(f"agate=threshold={f(0.012 + 0.02 * dr)}:ratio={f(1.5 + 3 * dr)}:range={f(max(0.05, 0.5 - 0.4 * dr))}"
                  f":attack=3:release={int(160 - 90 * dr)}:knee=4")
        fl.append(f"equalizer=f=400:t=q:w=1.2:g={f(-2.5 * dr)}")
    for (freq, kind), gain in zip(EQ_BANDS, v.get("eq") or []):
        g = float(gain or 0)
        if abs(g) < 0.05:
            continue
        if kind == "lowshelf":
            fl.append(f"lowshelf=f={freq}:g={f(g)}")
        elif kind == "highshelf":
            fl.append(f"highshelf=f={freq}:g={f(g)}")
        else:
            fl.append(f"equalizer=f={freq}:t=q:w=1.1:g={f(g)}")
    cl = float(v.get("clarity") or 0)
    if cl > 0:
        fl.append(f"equalizer=f=250:t=q:w=1.0:g={f(-2.5 * cl)}")
        fl.append(f"equalizer=f=3200:t=q:w=0.9:g={f(3.5 * cl)}")
        fl.append(f"highshelf=f=9000:g={f(2.5 * cl)}")
    if v.get("deess"):
        fl.append("deesser=i=0.35:m=0.5:f=0.5")
    if v.get("compress"):
        fl.append("acompressor=threshold=0.1:ratio=3:attack=8:release=160:makeup=1.6:knee=3")
    vol = float(v.get("volume") if v.get("volume") is not None else 1)
    if abs(vol - 1) > 1e-3:
        fl.append(f"volume={f(vol)}")
    return fl
