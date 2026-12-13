from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading

from .config import Settings


_model_cache: dict[tuple[str, str, str], tuple[object, threading.Lock]] = {}
_model_cache_lock = threading.Lock()


def transcribe_audio(audio: bytes, settings: Settings) -> str:
    if not audio:
        raise ValueError("audio upload is empty")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("Speech recognition is optional; install faster-whisper first") from exc

    key = (settings.stt_model, settings.stt_device, settings.stt_compute_type)
    with _model_cache_lock:
        cached = _model_cache.get(key)
        if cached is None:
            model = WhisperModel(
                settings.stt_model,
                device=settings.stt_device,
                compute_type=settings.stt_compute_type,
            )
            cached = (model, threading.Lock())
            _model_cache[key] = cached

    model, model_lock = cached
    temp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as handle:
            handle.write(audio)
            temp_path = handle.name
        options = {"vad_filter": True}
        if settings.stt_language:
            options["language"] = settings.stt_language
        with model_lock:
            segments, _ = model.transcribe(temp_path, **options)
            return " ".join(segment.text.strip() for segment in segments).strip()
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _detect_tts_language(text: str) -> str:
    arabic = sum(1 for char in text if "\u0600" <= char <= "\u06FF")
    letters = sum(1 for char in text if char.isalpha())
    return "ar" if letters and arabic / letters >= 0.2 else "en"


def synthesize_speech(text: str, settings: Settings, language: str | None = None) -> bytes:
    if not text.strip():
        raise ValueError("text cannot be empty")
    selected_language = language if language in {"ar", "en"} else _detect_tts_language(text)
    configured_path = (
        settings.piper_model_path_ar if selected_language == "ar"
        else settings.piper_model_path_en
    )
    model_path = configured_path or settings.piper_model_path
    if not model_path:
        raise RuntimeError(
            "Set PIPER_MODEL_PATH or the language-specific PIPER_MODEL_PATH_AR / PIPER_MODEL_PATH_EN"
        )
    if not os.path.isfile(model_path):
        raise RuntimeError("Piper voice model file was not found")
    executable = shutil.which(settings.piper_executable)
    if not executable:
        raise RuntimeError("Piper executable not found; install Piper first")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as output:
        output_path = output.name
    try:
        result = subprocess.run(
            [executable, "--model", model_path, "--output_file", output_path],
            input=text,
            text=True,
            capture_output=True,
            timeout=90,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError("Piper failed: " + result.stderr[-1000:])
        with open(output_path, "rb") as audio_file:
            audio = audio_file.read()
        if not audio:
            raise RuntimeError("Piper returned empty audio")
        return audio
    finally:
        if os.path.exists(output_path):
            os.unlink(output_path)
