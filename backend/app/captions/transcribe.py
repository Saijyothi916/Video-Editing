"""Speech → word-timed transcript with faster-whisper (local; CPU int8 or CUDA float16).

Languages: English ("en"), Telugu ("te") or auto-detect. Telugu accuracy depends heavily
on model size: use "medium" or "large-v3" for Telugu; "small" is fine for English.
Models download once from Hugging Face into data/models/whisper and then run offline.
"""
from __future__ import annotations

import threading

from .. import ffutil
from ..config import MODELS_DIR, WHISPER_DEVICE, WHISPER_MODEL

_models: dict = {}
_lock = threading.Lock()
MODEL_SIZES = ["tiny", "base", "small", "medium", "large-v3"]


def _device() -> tuple[str, str]:
    if WHISPER_DEVICE == "cpu":
        return "cpu", "int8"
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


def get_model(size: str | None = None):
    from faster_whisper import WhisperModel
    size = size if size in MODEL_SIZES else WHISPER_MODEL
    device, ctype = _device()
    key = (size, device)
    with _lock:
        if key not in _models:
            _models[key] = WhisperModel(size, device=device, compute_type=ctype,
                                        download_root=str(MODELS_DIR / "whisper"))
        return _models[key]


def transcribe(job, path: str, duration: float, language: str | None = None, model: str | None = None,
               p0: float = 0.0, p1: float = 1.0) -> dict:
    job.update(p0, "Loading speech model (first run downloads it)")
    m = get_model(model)
    job.update(p0 + (p1 - p0) * 0.05, "Listening")
    audio = ffutil.decode_audio(path, sr=16000)
    lang = None if language in (None, "", "auto") else language
    segments, info = m.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 300},
                                  beam_size=5, condition_on_previous_text=False,
                                  initial_prompt=None)
    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if not text:
                continue
            words.append({"start": round(float(w.start), 3), "end": round(float(w.end), 3), "text": text,
                          "conf": round(float(w.probability), 3)})
        job.update(p0 + (p1 - p0) * (0.05 + 0.95 * min(1.0, seg.end / max(duration, 0.1))),
                   f"Transcribed {seg.end:.0f}s of {duration:.0f}s")
    _fix_overlaps(words)
    return {"language": info.language, "languageProbability": round(float(info.language_probability), 3),
            "model": model if model in MODEL_SIZES else WHISPER_MODEL,
            "words": words}


def _fix_overlaps(words: list[dict]) -> None:
    for a, b in zip(words, words[1:]):
        if b["start"] < a["end"]:
            mid = (a["end"] + b["start"]) / 2
            a["end"], b["start"] = mid, mid
        if a["end"] - a["start"] < 0.05:
            a["end"] = a["start"] + 0.05


def voice_prompt(path: str, model: str | None = None) -> dict:
    """A spoken instruction → English text (Whisper translates Telugu and other languages)."""
    m = get_model(model)
    audio = ffutil.decode_audio(path, sr=16000)
    if len(audio) < 16000 * 0.3:
        return {"text": "", "language": None}
    segments, info = m.transcribe(audio, task="translate", vad_filter=True, beam_size=5)
    text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "language": info.language}
