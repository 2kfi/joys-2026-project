from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from .config import Settings


_whisper_models: dict[tuple[str, str, str], object] = {}


def transcribe_audio(audio: bytes, settings: Settings) -> str:
    if not audio:
        raise ValueError("audio upload is empty")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("Speech recognition is optional; install faster-whisper first") from exc

    key = (settings.stt_model, settings.stt_device, settings.stt_compute_type)
    model = _whisper_models.get(key)
    if model is None:
        model = WhisperModel(
            settings.stt_model,
            device=settings.stt_device,
            compute_type=settings.stt_compute_type,
        )
        _whisper_models[key] = model

    temp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as handle:
            handle.write(audio)
            temp_path = handle.name
        options = {"vad_filter": True}
        if settings.stt_language:
            options["language"] = settings.stt_language
        segments, _ = model.transcribe(temp_path, **options)
        return " ".join(segment.text.strip() for segment in segments).strip()
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def synthesize_speech(text: str, settings: Settings) -> bytes:
    if not settings.piper_model_path:
        raise RuntimeError("Set PIPER_MODEL_PATH to enable speech synthesis")
    executable = shutil.which(settings.piper_executable)
    if not executable:
        raise RuntimeError("Piper executable not found; install Piper first")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as output:
        output_path = output.name
    try:
        result = subprocess.run(
            [executable, "--model", settings.piper_model_path, "--output_file", output_path],
            input=text,
            text=True,
            capture_output=True,
            timeout=90,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError("Piper failed: " + result.stderr[-1000:])
        with open(output_path, "rb") as audio_file:
            return audio_file.read()
    finally:
        if os.path.exists(output_path):
            os.unlink(output_path)
