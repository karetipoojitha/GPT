"""LLM service: LangChain + Azure OpenAI (or any OpenAI-compatible API).

LangChain pieces used here:
  - ChatPromptTemplate: a reusable prompt with slots ({system_prompt}, history, {message})
  - MessagesPlaceholder: where earlier conversation turns are inserted (memory)
  - AzureChatOpenAI / ChatOpenAI: LangChain chat-model wrappers. Both implement the
    same BaseChatModel interface, so the rest of the code doesn't care which is used.
  - `prompt | model`: LCEL (LangChain Expression Language) pipes the filled
    prompt into the model, producing a "chain" we can .invoke()
  - chain.stream(): the same chain, but the reply arrives in small pieces
    ("chunks") as the model writes it. Adding chunks together (`a + b`) merges
    their text, token usage and metadata into one message.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Generator
from dataclasses import dataclass

import openai
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from app.core.config import Settings
from app.core.exceptions import LLMNotConfiguredError, LLMServiceError
from app.services.chat.prompts import build_system_prompt, render_links
from app.services.wellbeing.support_service import SupportDecision
from app.services.mood.sentiment_service import MoodAnalysis

logger = logging.getLogger(__name__)

PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "{system_prompt}"),
        MessagesPlaceholder("history"),   # previous turns (conversation memory)
        ("human", "{message}"),
    ]
)


@dataclass
class ChatTurn:
    """One earlier message in the conversation."""

    role: str      # "user" | "assistant"
    content: str
    links: list[dict] | None = None   # content read from links in this message (user turns)


@dataclass
class LLMReply:
    content: str
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    model: str | None
    finish_reason: str | None = None   # "stop" = finished; "length" = cut off at max_tokens


def to_langchain_messages(history: list[ChatTurn]) -> list[BaseMessage]:
    """Convert our ChatTurn objects into LangChain message objects."""
    mapping = {"user": HumanMessage, "assistant": AIMessage}
    return [mapping[turn.role](content=turn.content) for turn in history]


def _common_kwargs(settings: Settings) -> dict:
    """Generation settings shared by every provider."""
    kwargs = dict(
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,    # retries 429/5xx with backoff
        # When streaming, ask for token usage in a last extra chunk. LangChain only
        # does this by default for api.openai.com, not for Groq or Azure.
        stream_usage=True,
    )
    if settings.llm_temperature is not None:
        kwargs["temperature"] = settings.llm_temperature
    return kwargs


def create_azure_chat_model(settings: Settings) -> BaseChatModel:
    """Build the AzureChatOpenAI client from settings (secrets come from .env)."""
    if not settings.azure_openai_configured:
        raise LLMNotConfiguredError("Azure OpenAI is not configured")

    # Imported lazily so tests and keyless runs don't need the client.
    from langchain_openai import AzureChatOpenAI

    return AzureChatOpenAI(
        azure_endpoint=settings.azure_openai_endpoint,
        azure_deployment=settings.azure_openai_deployment,
        api_version=settings.azure_openai_api_version,
        api_key=settings.azure_openai_api_key,   # SecretStr: never printed
        **_common_kwargs(settings),
    )


def create_openai_compatible_chat_model(settings: Settings) -> BaseChatModel:
    """Build a ChatOpenAI client for an OpenAI-compatible API (e.g. GitHub Models)."""
    if not settings.openai_compatible_configured:
        raise LLMNotConfiguredError("OpenAI-compatible LLM is not configured")

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        base_url=settings.openai_compatible_base_url,
        api_key=settings.openai_compatible_api_key,   # SecretStr: never printed
        model=settings.openai_compatible_model,
        **_common_kwargs(settings),
    )


def create_chat_model(settings: Settings) -> BaseChatModel:
    """Factory: pick the LangChain chat model for the configured provider."""
    if settings.llm_provider == "azure":
        return create_azure_chat_model(settings)
    return create_openai_compatible_chat_model(settings)


def _translate_error(exc: Exception) -> LLMServiceError:
    """Map SDK errors to safe messages, and remember the error's type for monitoring."""
    error = _safe_error(exc)
    error.error_type = type(exc).__name__
    return error


def _safe_error(exc: Exception) -> LLMServiceError:
    """Raw SDK errors may include request details, so users only see these messages."""
    if isinstance(exc, openai.AuthenticationError):
        return LLMServiceError("The AI service rejected our credentials. Check the API key in backend/.env.", 502)
    if isinstance(exc, openai.NotFoundError):
        return LLMServiceError("The AI model or deployment was not found. Check the model/deployment name and endpoint in backend/.env.", 502)
    if isinstance(exc, openai.RateLimitError):
        return LLMServiceError("The AI service is busy (rate limit reached). Please try again shortly.", 429)
    if isinstance(exc, openai.APITimeoutError):
        return LLMServiceError("The AI service took too long to respond. Please try again.", 504)
    if isinstance(exc, openai.BadRequestError):
        # Includes Azure content-filter rejections.
        return LLMServiceError("The AI service could not process this message (it may have been blocked by the content filter).", 400)
    if isinstance(exc, openai.APIStatusError) and exc.status_code == 413:
        # Groq answers 413 when one request is bigger than the plan's tokens-per-minute limit.
        return LLMServiceError(
            "This message (with any linked content) is too long for the AI service's limit. "
            "Try asking about one link at a time, or set a smaller LINK_MAX_CHARS in backend/.env.", 413,
        )
    if isinstance(exc, openai.APIConnectionError):
        return LLMServiceError("Could not reach the AI service. Check the endpoint and network connection.", 502)
    return LLMServiceError("The AI service failed to generate a reply.", 502)


class LLMService:
    """Generates mood-aware replies. The chat model is created on first use."""

    def __init__(self, settings: Settings, chat_model: BaseChatModel | None = None) -> None:
        self._settings = settings
        self._chat_model = chat_model   # tests inject a fake model here

    @property
    def chat_model(self) -> BaseChatModel:
        if self._chat_model is None:
            self._chat_model = create_chat_model(self._settings)
        return self._chat_model

    def generate_reply(
        self,
        message: str,
        mood: MoodAnalysis,
        history: list[ChatTurn] | None = None,
        support: SupportDecision | None = None,
        links: list[dict] | None = None,
    ) -> LLMReply:
        reply = self._invoke(PROMPT, _reply_inputs(message, mood, history, support, links))
        _log_reply(mood, support, reply)
        return reply

    def stream_reply(
        self,
        message: str,
        mood: MoodAnalysis,
        history: list[ChatTurn] | None = None,
        support: SupportDecision | None = None,
        links: list[dict] | None = None,
    ) -> Generator[str, None, LLMReply]:
        """Like generate_reply, but yields the reply's text piece by piece.

        It's a generator: loop over it to get the text pieces. When it ends, its
        `return` value is the complete LLMReply (the full text plus metrics), which
        the caller gets with `reply = yield from llm.stream_reply(...)`.
        """
        reply = yield from self._stream(PROMPT, _reply_inputs(message, mood, history, support, links))
        _log_reply(mood, support, reply)
        return reply

    def complete(self, prompt: ChatPromptTemplate, inputs: dict) -> LLMReply:
        """Run any prompt through the same model (used by the AI judge)."""
        return self._invoke(prompt, inputs)

    def _invoke(self, prompt: ChatPromptTemplate, inputs: dict) -> LLMReply:
        """Call the model, timing it and reading token usage from the response."""
        chain = prompt | self.chat_model
        start = time.perf_counter()
        try:
            response = chain.invoke(inputs)
        except LLMNotConfiguredError:
            raise
        except Exception as exc:
            # Log the error type only: messages can contain request data.
            logger.error("LLM call failed: %s", type(exc).__name__)
            raise _translate_error(exc) from exc
        return _to_reply(response, int((time.perf_counter() - start) * 1000))

    def _stream(self, prompt: ChatPromptTemplate, inputs: dict) -> Generator[str, None, LLMReply]:
        """Stream the model's reply, yielding text as it arrives."""
        chain = prompt | self.chat_model
        start = time.perf_counter()
        first_text_ms: int | None = None
        full: AIMessageChunk | None = None    # all chunks so far, added together
        try:
            for chunk in chain.stream(inputs):
                full = chunk if full is None else full + chunk
                # The usage chunk at the end has no text; reasoning models may also
                # send chunks with only metadata while they "think".
                text = chunk.content if isinstance(chunk.content, str) else ""
                if text:
                    if first_text_ms is None:
                        first_text_ms = int((time.perf_counter() - start) * 1000)
                    yield text
        except LLMNotConfiguredError:
            raise
        except Exception as exc:
            logger.error("LLM stream failed: %s", type(exc).__name__)
            raise _translate_error(exc) from exc
        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.info("LLM stream: first text after %sms, finished after %dms", first_text_ms, latency_ms)
        return _to_reply(full or AIMessageChunk(content=""), latency_ms)


def _reply_inputs(
    message: str, mood: MoodAnalysis, history: list[ChatTurn] | None, support: SupportDecision | None,
    links: list[dict] | None = None,
) -> dict:
    """Fill the chat prompt's slots: mood-aware instructions, memory, the new message.

    Content read from links is added after the message it came with. When the new
    message has no links, the most recent linked content still in memory is sent
    again, so follow-up questions ("what does it say about recall?") work. Only the
    most recent one, to stay within the LLM plan's token limit.
    """
    history = history or []
    turns = to_langchain_messages(history)
    if links:
        message = f"{message}{LINKS_SEPARATOR}{render_links(links)}"
    else:
        for i in range(len(history) - 1, -1, -1):
            if history[i].links:
                turns[i] = HumanMessage(content=f"{history[i].content}{LINKS_SEPARATOR}{render_links(history[i].links)}")
                break
    return {
        "system_prompt": build_system_prompt(mood, support, has_links=bool(links) or any(t.links for t in history)),
        "history": turns,
        "message": message,
    }


LINKS_SEPARATOR = chr(10) * 2   # a blank line between the message and its linked content


def _log_reply(mood: MoodAnalysis, support: SupportDecision | None, reply: LLMReply) -> None:
    # Metrics only: never log the conversation content.
    logger.info(
        "LLM reply: emotion=%s support=%s latency=%dms tokens=%s",
        mood.emotion, support.kind if support else None, reply.latency_ms, reply.total_tokens,
    )


def _to_reply(response: BaseMessage, latency_ms: int) -> LLMReply:
    """Read the text, token usage and model details from the model's answer."""
    usage = getattr(response, "usage_metadata", None) or {}
    metadata = getattr(response, "response_metadata", None) or {}
    return LLMReply(
        content=response.content if isinstance(response.content, str) else str(response.content),
        latency_ms=latency_ms,
        prompt_tokens=usage.get("input_tokens"),
        completion_tokens=usage.get("output_tokens"),
        total_tokens=usage.get("total_tokens"),
        model=metadata.get("model_name"),
        finish_reason=metadata.get("finish_reason"),
    )
