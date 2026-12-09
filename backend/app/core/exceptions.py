"""Application-specific exceptions.

Services raise these; `main.py` turns them into clean HTTP responses, so
routes stay thin and internal error details never reach the client.
"""


class MoodGPTError(Exception):
    """Base class for all MoodGPT errors."""


class ModelNotReadyError(MoodGPTError):
    """The sentiment/emotion models are not loaded (still loading or failed)."""


class ModelLoadError(MoodGPTError):
    """A model could not be downloaded or initialised."""


class AnalysisError(MoodGPTError):
    """Model inference failed for a given input."""


class LLMNotConfiguredError(MoodGPTError):
    """Azure OpenAI settings are missing or still placeholders."""


class LLMServiceError(MoodGPTError):
    """The LLM call failed. Carries a safe, user-facing message and HTTP status."""

    def __init__(self, user_message: str, status_code: int = 502, error_type: str | None = None) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.status_code = status_code
        # Short name of the underlying error (e.g. "RateLimitError"), for monitoring.
        self.error_type = error_type


class SessionNotFoundError(MoodGPTError):
    """No chat session with the given id."""


class MessageNotFoundError(MoodGPTError):
    """No message with the given id."""


class ConflictError(MoodGPTError):
    """The request no longer matches the data, e.g. redoing a reply that isn't the latest (HTTP 409)."""

    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


class NotAuthenticatedError(MoodGPTError):
    """No valid login: missing, expired or unknown session cookie (HTTP 401)."""


class ForbiddenError(MoodGPTError):
    """Logged in, but not allowed to do this, e.g. a non-admin opening admin pages (HTTP 403)."""


class AuthError(MoodGPTError):
    """A login/sign-up problem with a message that is safe to show (wrong password, taken username...)."""

    def __init__(self, user_message: str, status_code: int = 400) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.status_code = status_code
