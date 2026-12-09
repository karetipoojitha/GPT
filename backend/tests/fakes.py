"""Fake LangChain chat models for tests (no network, no API key)."""
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult


class RecordingChatModel(BaseChatModel):
    """Returns a fixed reply and remembers the messages it was sent."""

    reply: str = "Here is a helpful answer."
    received: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "recording-fake"

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        self.received.append(messages)
        message = AIMessage(
            content=self.reply,
            usage_metadata={"input_tokens": 120, "output_tokens": 30, "total_tokens": 150},
            response_metadata={"model_name": "fake-gpt"},
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


class FailingChatModel(BaseChatModel):
    """Raises the given exception, to test error handling."""

    error: Any = None

    @property
    def _llm_type(self) -> str:
        return "failing-fake"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise self.error


class StreamingChatModel(BaseChatModel):
    """Streams a reply in pieces, like a real model with stream_usage on.

    The last chunk has no text, only token usage and the finish reason, the way
    the OpenAI API sends it. With fail_after set, it raises after that many pieces.
    """

    pieces: list[str] = ["Here ", "is ", "a ", "streamed ", "answer."]
    fail_after: int | None = None
    error: Any = None
    received: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "streaming-fake"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        message = AIMessage(content="".join(self.pieces))
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        self.received.append(messages)
        for i, piece in enumerate(self.pieces):
            if self.fail_after is not None and i == self.fail_after:
                raise self.error
            yield ChatGenerationChunk(message=AIMessageChunk(content=piece))
        yield ChatGenerationChunk(message=AIMessageChunk(
            content="",
            usage_metadata={"input_tokens": 100, "output_tokens": 5, "total_tokens": 105},
            response_metadata={"model_name": "fake-stream", "finish_reason": "stop"},
        ))
