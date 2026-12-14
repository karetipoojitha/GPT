"""Voice messages: turn a short recording into text with a speech-to-text model.

    browser records (MediaRecorder, webm/opus) ─► POST /api/voice/transcribe ─► Whisper ─► text

The text goes back into the message box, so the user can check and fix it before
sending; from there it's an ordinary message (mood analysis, reply, everything).
Nothing is stored: the recording is only kept in memory for the request.

The model (TRANSCRIBE_MODEL, default Groq's whisper-large-v3-turbo) uses the same
provider and key as the chat model. Every call is logged for monitoring (kind "speech").
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import openai

from app.core.config import Settings
from app.core.exceptions import LLMNotConfiguredError, LLMServiceError
from app.models.monitoring import LLMCall
from app.services.monitoring.evaluation_service import error_call
from app.services.chat.llm_service import _translate_error

logger = logging.getLogger(__name__)

# What browsers record (Chrome/Edge: webm, Safari: mp4) plus common audio files.
AUDIO_TYPES = {
    "audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav", "audio/flac": "flac", "audio/m4a": "m4a",
}
# Whisper sometimes "hears" words in silence; a segment it's this sure is silence is dropped.
NO_SPEECH = 0.6


@dataclass
class Transcript:
    text: str
    language: str | None = None
    duration: float | None = None   # seconds of audio


class SpeechService:
    def __init__(self, settings: Settings, client=None, log_call: Callable[[LLMCall], None] | None = None) -> None:
        self._settings = settings
        self._client = client          # tests inject a fake client here
        self.log_call = log_call

    def with_log(self, log_call: Callable[[LLMCall], None] | None) -> SpeechService:
        return SpeechService(self._settings, self._client, log_call)

    @property
    def client(self):
        if self._client is None:
            self._client = create_speech_client(self._settings)
        return self._client

    def transcribe(self, data: bytes, mime: str) -> Transcript:
        """The words in a recording. Raises LLMServiceError with a message safe to show."""
        base = mime.split(";")[0].strip().lower()
        if base not in AUDIO_TYPES:
            raise LLMServiceError("This kind of recording can't be read. Try recording again.", 415)
        model = self._settings.transcribe_model
        start = time.perf_counter()
        try:
            kwargs = {"language": self._settings.transcribe_language} if self._settings.transcribe_language else {}
            result = self.client.audio.transcriptions.create(
                model=model, file=(f"voice.{AUDIO_TYPES[base]}", data, base),
                response_format="verbose_json", temperature=0, **kwargs,
            )
        except LLMNotConfiguredError as exc:
            self._log(error_call(exc, "speech"))
            raise LLMServiceError("Voice messages aren't set up (check TRANSCRIBE_MODEL in backend/.env).", 503) from exc
        except Exception as exc:
            error = _translate_error(exc)
            if isinstance(exc, openai.BadRequestError):
                error = LLMServiceError("The recording couldn't be understood. Try recording again.", 400)
                error.error_type = type(exc).__name__
            logger.error("Transcription failed: %s", error.error_type)
            self._log(error_call(error, "speech"))
            raise error from exc
        self._log(LLMCall(kind="speech", status="ok", model=model,
                          latency_ms=int((time.perf_counter() - start) * 1000)))
        return Transcript(text=spoken_text(result), language=getattr(result, "language", None),
                          duration=getattr(result, "duration", None))

    def _log(self, call: LLMCall) -> None:
        if self.log_call is not None:
            try:
                self.log_call(call)
            except Exception:  # noqa: BLE001  (monitoring must never break voice)
                logger.exception("Couldn't log a speech call")


def spoken_text(result) -> str:
    """The transcript, without segments Whisper itself thinks are silence."""
    segments = getattr(result, "segments", None)
    if not segments:
        return (getattr(result, "text", "") or "").strip()
    def value(segment, key):
        return segment.get(key) if isinstance(segment, dict) else getattr(segment, key, None)
    kept = [value(s, "text") or "" for s in segments if (value(s, "no_speech_prob") or 0) < NO_SPEECH]
    return " ".join(t.strip() for t in kept if t.strip())


def create_speech_client(settings: Settings):
    """An OpenAI SDK client for the configured provider (the same key as the chat model)."""
    if not settings.transcribe_model:
        raise LLMNotConfiguredError("TRANSCRIBE_MODEL is empty")
    common = dict(timeout=settings.llm_timeout_seconds, max_retries=settings.llm_max_retries)
    if settings.llm_provider == "azure":
        if not settings.azure_openai_configured:
            raise LLMNotConfiguredError("Azure OpenAI is not configured")
        return openai.AzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint, api_version=settings.azure_openai_api_version,
            api_key=settings.azure_openai_api_key.get_secret_value(), **common,
        )
    if not settings.openai_compatible_configured:
        raise LLMNotConfiguredError("OpenAI-compatible LLM is not configured")
    return openai.OpenAI(
        base_url=settings.openai_compatible_base_url,
        api_key=settings.openai_compatible_api_key.get_secret_value(), **common,
    )
