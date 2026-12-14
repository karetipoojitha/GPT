"""Tests for prompt building and the LLM service (fake chat models, no Azure)."""
import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.exceptions import LLMNotConfiguredError, LLMServiceError
from app.services.chat.llm_service import (
    ChatTurn,
    LLMService,
    create_azure_chat_model,
    create_chat_model,
)
from app.services.chat.prompts import EMOTION_GUIDANCE, build_system_prompt
from app.services.mood.sentiment_service import MoodAnalysis
from tests.fakes import FailingChatModel, RecordingChatModel


def make_mood(emotion="Confused", confidence=0.9, sentiment="Negative") -> MoodAnalysis:
    return MoodAnalysis(
        sentiment=sentiment, sentiment_confidence=0.8, sentiment_scores={},
        emotion=emotion, emotion_confidence=confidence, emotion_scores={},
    )


# ---------- prompts ----------
@pytest.mark.parametrize("emotion", list(EMOTION_GUIDANCE))
def test_system_prompt_contains_guidance_for_each_emotion(emotion):
    prompt = build_system_prompt(make_mood(emotion))
    assert EMOTION_GUIDANCE[emotion] in prompt
    assert f"Emotion: {emotion}" in prompt


def test_low_confidence_softens_tone_adaptation():
    assert "weak signal" in build_system_prompt(make_mood(confidence=0.3))
    assert "clear signal" in build_system_prompt(make_mood(confidence=0.9))


# ---------- LLM service ----------
def test_generate_reply_sends_system_history_and_message():
    model = RecordingChatModel(received=[])
    service = LLMService(Settings(), chat_model=model)
    history = [ChatTurn("user", "What is Python?"), ChatTurn("assistant", "A language.")]

    reply = service.generate_reply("I still don't get it", make_mood("Confused"), history)

    sent = model.received[0]
    assert [type(m) for m in sent] == [SystemMessage, HumanMessage, AIMessage, HumanMessage]
    assert "Emotion: Confused" in sent[0].content          # mood reached the LLM
    assert sent[1].content == "What is Python?"            # memory in order
    assert sent[-1].content == "I still don't get it"      # current message last
    assert reply.content == "Here is a helpful answer."
    assert reply.total_tokens == 150 and reply.model == "fake-gpt"
    assert reply.latency_ms >= 0


_REQ = httpx.Request("POST", "https://example.openai.azure.com")


@pytest.mark.parametrize(
    "error, status, text",
    [
        (openai.AuthenticationError("x", response=httpx.Response(401, request=_REQ), body=None), 502, "credentials"),
        (openai.NotFoundError("x", response=httpx.Response(404, request=_REQ), body=None), 502, "deployment"),
        (openai.RateLimitError("x", response=httpx.Response(429, request=_REQ), body=None), 429, "busy"),
        (openai.APITimeoutError(request=_REQ), 504, "too long"),
        (openai.BadRequestError("x", response=httpx.Response(400, request=_REQ), body=None), 400, "content filter"),
        (RuntimeError("boom"), 502, "failed"),
    ],
)
def test_sdk_errors_become_safe_messages(error, status, text):
    service = LLMService(Settings(), chat_model=FailingChatModel(error=error))
    with pytest.raises(LLMServiceError) as info:
        service.generate_reply("hi", make_mood())
    assert info.value.status_code == status
    assert text in info.value.user_message


# ---------- Azure client construction (no network calls) ----------
REAL_LOOKING = dict(
    azure_openai_api_key="test-key-1234567890",
    azure_openai_endpoint="https://example.openai.azure.com/",
    azure_openai_deployment="chat-deployment",
)


def test_unconfigured_azure_raises_clear_error():
    with pytest.raises(LLMNotConfiguredError):
        create_azure_chat_model(Settings(azure_openai_api_key=None))


def test_azure_client_built_from_settings():
    model = create_azure_chat_model(Settings(**REAL_LOOKING, llm_temperature=0.5))
    assert model.deployment_name == "chat-deployment"
    assert model.temperature == 0.5
    assert "test-key-1234567890" not in repr(model)   # key stays hidden


def test_temperature_omitted_when_null():
    model = create_azure_chat_model(Settings(**REAL_LOOKING, llm_temperature=None))
    assert model.temperature is None


# ---------- provider selection (no network calls) ----------
GROQ_LIKE = dict(
    llm_provider="openai_compatible",
    openai_compatible_base_url="https://api.groq.com/openai/v1",
    openai_compatible_api_key="test-token-1234567890",
    openai_compatible_model="openai/gpt-oss-120b",
)


def test_factory_builds_azure_client():
    model = create_chat_model(Settings(**REAL_LOOKING, llm_provider="azure"))
    assert type(model).__name__ == "AzureChatOpenAI"


def test_factory_builds_openai_compatible_client():
    model = create_chat_model(Settings(**GROQ_LIKE))
    assert type(model).__name__ == "ChatOpenAI"
    assert model.model_name == "openai/gpt-oss-120b"
    assert model.openai_api_base == "https://api.groq.com/openai/v1"
    assert "test-token-1234567890" not in repr(model)


def test_placeholder_token_is_not_configured():
    settings = Settings(**{**GROQ_LIKE, "openai_compatible_api_key": "your-groq-api-key-here"})
    assert settings.llm_configured is False
    with pytest.raises(LLMNotConfiguredError):
        create_chat_model(settings)


def test_secret_values_lists_both_keys_for_log_masking():
    settings = Settings(**REAL_LOOKING, **{k: v for k, v in GROQ_LIKE.items()})
    assert set(settings.secret_values) == {"test-key-1234567890", "test-token-1234567890"}
