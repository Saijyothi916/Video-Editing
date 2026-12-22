"""Original background music, synthesised in code (royalty-free by construction).

Ported from the underscore of the Meta Ads reel (Saijyothi916-claude-video-effects, branch
claude/instagram-reel-enhancement-ztyutm, edit/reel-948/pipeline/music.py) and made vectorised,
length-aware and available in a few moods. Soft pad, gentle arpeggio, warm sub, light pulse; it
fades in and out and is mixed low under the voice (ducked) by the renderer.
"""
from __future__ import annotations

import wave

import numpy as np

SR = 44100
MOODS = {
    # chords (MIDI), bpm, pulse level, arpeggio level, brightness
    "calm": ([[57, 60, 64, 67], [53, 57, 60, 64], [48, 52, 55, 59], [55, 59, 62, 65]], 78, 0.18, 0.08, 0.035),
    "upbeat": ([[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 65], [55, 59, 62, 67]], 108, 0.42, 0.12, 0.06),
    "corporate": ([[62, 66, 69, 73], [59, 62, 66, 69], [55, 59, 62, 66], [57, 61, 64, 68]], 96, 0.3, 0.11, 0.05),
    "cinematic": ([[50, 57, 62, 65], [46, 53, 58, 62], [43, 50, 55, 58], [45, 52, 57, 61]], 70, 0.12, 0.06, 0.03),
    "warm": ([[55, 59, 62, 66], [52, 55, 59, 62], [48, 52, 55, 59], [50, 54, 57, 60]], 86, 0.22, 0.1, 0.04),
}


def _n2f(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def _lowpass(x: np.ndarray, a: float) -> np.ndarray:
    """One-pole low-pass, as an FIR of its (truncated) impulse response."""
    n = int(min(4000, max(8, 6 / a)))
    k = a * (1 - a) ** np.arange(n)
    return np.convolve(x, k / k.sum(), mode="full")[: len(x)]


def make_bed(path: str, duration: float, mood: str = "calm", seed: int = 3) -> str:
    chords, bpm, pulse_lv, arp_lv, bright = MOODS.get(mood, MOODS["calm"])
    T = max(3.0, float(duration))
    t = np.arange(int(SR * T)) / SR
    beat = 60.0 / bpm
    clen = 8 * beat
    pad, arp, sub = np.zeros_like(t), np.zeros_like(t), np.zeros_like(t)
    for k in range(int(T / clen) + 1):
        ch = chords[k % len(chords)]
        s0 = k * clen
        i0, i1 = int(s0 * SR), min(len(t), int((s0 + clen + 0.6) * SR))
        if i0 >= len(t):
            break
        tt = t[i0:i1] - s0
        env = np.clip(tt / 1.2, 0, 1) * np.clip((clen + 0.6 - tt) / 0.9, 0, 1)
        for nn in ch:
            f = _n2f(nn)
            for det in (-0.12, 0.0, 0.13):
                pad[i0:i1] += env * (2 * ((tt * f * 2 ** (det / 12)) % 1) - 1) * 0.05
        sub[i0:i1] += env * np.sin(2 * np.pi * _n2f(ch[0] - 12) * tt) * 0.18
        for i in range(int(clen / (beat / 2))):
            st = s0 + i * beat / 2
            j0, j1 = int(st * SR), min(len(t), int((st + 1.2) * SR))
            if j0 >= len(t):
                break
            x = t[j0:j1] - st
            nn = ch[[0, 2, 1, 3, 2, 1, 3, 2][i % 8]] + 12
            arp[j0:j1] += np.sin(2 * np.pi * _n2f(nn) * x) * np.exp(-x * 5) * arp_lv * (1 + 0.3 * np.sin(2 * np.pi * _n2f(nn) * 2 * x))
    pad = _lowpass(pad, bright)
    pulse = np.zeros_like(t)
    for b in np.arange(1.5, T - 1.0, beat):
        j0, j1 = int(b * SR), min(len(t), int((b + 0.35) * SR))
        x = t[j0:j1] - b
        pulse[j0:j1] += np.sin(2 * np.pi * (55 + 70 * np.exp(-x * 30)) * x) * np.exp(-x * 9) * pulse_lv
    mix = pad + arp * np.clip((t - 1.5) / 1.5, 0, 1) + sub + pulse
    mix *= np.clip(t / 0.8, 0, 1) * np.clip((T - t) / 1.8, 0, 1)
    st = np.stack([mix, np.roll(mix, int(0.012 * SR))], 1)
    st /= (np.abs(st).max() or 1.0) * 1.12
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((st * 32767).astype(np.int16).tobytes())
    return str(path)
