"""Voice messages: recordings turned into text, with a fake speech-to-text client."""
from types import SimpleNamespace

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_speech_service
from app.core.config import Settings
from app.main import app
from app.services.readers.speech_service import SpeechService, spoken_text

SPOKEN = "I had a really stressful day at work today."


class FakeWhisper:
    """Looks like openai.OpenAI(): client.audio.transcriptions.create(...)."""

    def __init__(self, result=None, error=None):
        self.result = result or SimpleNamespace(
            text=" " + SPOKEN, language="English", duration=4.2,
            segments=[{"text": " " + SPOKEN, "no_speech_prob": 0.01}],
        )
        self.error = error
        self.calls = []
        self.audio = SimpleNamespace(transcriptions=self)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


def api_error(cls, status):
    response = httpx.Response(status, request=httpx.Request("POST", "https://api.example.com/audio"))
    return cls("failed", response=response, body=None)


@pytest.fixture
def whisper():
    return FakeWhisper()


@pytest.fixture
def client(db_session, whisper):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_speech_service] = lambda: SpeechService(Settings(), client=whisper)
    yield TestClient(app)
    app.dependency_overrides.clear()


def record(client, data=b"\x1aE\xdf\xa3 webm audio", mime="audio/webm;codecs=opus"):
    return client.post("/api/voice/transcribe", content=data, headers={"Content-Type": mime})


# ---------- transcribing ----------
def test_a_recording_becomes_text(client, whisper):
    response = record(client)
    assert response.status_code == 200
    assert response.json() == {"text": SPOKEN, "language": "English", "duration": 4.2}
    call = whisper.calls[0]
    assert call["model"] == "whisper-large-v3-turbo" and call["file"][0] == "voice.webm"
    assert call["file"][2] == "audio/webm" and "language" not in call       # language is detected


def test_safari_and_audio_files_work(client, whisper):
    assert record(client, mime="audio/mp4").status_code == 200
    assert record(client, mime="audio/x-wav").status_code == 200
    assert [c["file"][0] for c in whisper.calls] == ["voice.mp4", "voice.wav"]


def test_silence_is_not_turned_into_words():
    heard = SimpleNamespace(text="Thank you.", segments=[
        {"text": " Hello there.", "no_speech_prob": 0.05},
        {"text": " Thank you.", "no_speech_prob": 0.92},    # Whisper's classic guess for silence
    ])
    assert spoken_text(heard) == "Hello there."


def test_an_empty_recording_says_so(client, whisper):
    whisper.result = SimpleNamespace(text="", segments=[{"text": " you", "no_speech_prob": 0.97}])
    response = record(client)
    assert response.status_code == 422 and "couldn't hear any words" in response.json()["detail"]


@pytest.mark.parametrize("data, mime, status, phrase", [
    (b"", "audio/webm", 400, "empty"),
    (b"x" * 10, "video/mp4", 415, "can't be read"),
])
def test_bad_recordings_are_refused(client, whisper, data, mime, status, phrase):
    response = record(client, data, mime)
    assert response.status_code == status and phrase in response.json()["detail"] and whisper.calls == []


def test_huge_recordings_are_refused_before_reading(client, whisper):
    response = client.post("/api/voice/transcribe", content=b"x" * 10_000_001, headers={"Content-Type": "audio/webm"})
    assert response.status_code == 413 and "recording is too big" in response.json()["detail"]


@pytest.mark.parametrize("error, status, phrase", [
    (api_error(openai.RateLimitError, 429), 429, "busy"),
    (api_error(openai.BadRequestError, 400), 400, "couldn't be understood"),
])
def test_service_errors_are_explained_and_logged(client, whisper, error, status, phrase):
    whisper.error = error
    response = record(client)
    assert response.status_code == status and phrase in response.json()["detail"]
    errors = client.get("/api/monitoring").json()["errors_by_type"]
    assert errors[0]["error_type"].endswith("(voice)")


def test_monitoring_counts_voice_messages(client):
    record(client)
    record(client)
    calls = client.get("/api/monitoring").json()["calls"]
    assert calls["speech_calls"] == 2 and calls["total"] == 0      # not counted as chat replies


def test_voice_can_be_turned_off(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        response = record(TestClient(app))      # conftest turns the speech service off
        assert response.status_code == 503 and "TRANSCRIBE_MODEL" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()
