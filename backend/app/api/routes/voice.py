"""Voice messages: turn a recording into text for the message box.

    POST /api/voice/transcribe     body: the recording's raw bytes
                                   Content-Type: the recording's type (e.g. audio/webm)

Returns {text, language, duration}. Nothing is stored; the user checks the text and
sends it as a normal message.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.api.dependencies import get_current_user, get_request_speech
from app.api.uploads import read_body
from app.core.config import get_settings
from app.core.exceptions import LLMServiceError
from app.models.user import User
from app.schemas.voice import TranscriptOut
from app.services.readers.speech_service import SpeechService

router = APIRouter(prefix="/voice", tags=["voice"])


@router.post("/transcribe", response_model=TranscriptOut)
async def transcribe(
    request: Request,
    _: User = Depends(get_current_user),
    speech: SpeechService | None = Depends(get_request_speech),
) -> TranscriptOut:
    if speech is None:
        raise HTTPException(503, detail="Voice messages are turned off (TRANSCRIBE_MODEL is empty in backend/.env).")
    data = await read_body(request, get_settings().voice_max_bytes, "recording")
    try:
        result = await run_in_threadpool(speech.transcribe, data, request.headers.get("content-type", ""))
    except LLMServiceError as exc:
        raise HTTPException(exc.status_code, detail=exc.user_message) from exc
    if not result.text:
        raise HTTPException(422, detail="I couldn't hear any words in that recording. Try again a bit closer to the microphone.")
    return TranscriptOut(text=result.text, language=result.language, duration=result.duration)
