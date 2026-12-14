"""FastAPI application entry point (the 'composition root').

Run with:  python -m uvicorn app.main:app --reload --port 8000
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import analysis, auth, chat, checkin, dashboard, files, health, important, insights, monitoring, sessions, voice
from app.core.config import get_settings
from app.core.exceptions import (
    AnalysisError,
    AuthError,
    ConflictError,
    ForbiddenError,
    LLMNotConfiguredError,
    LLMServiceError,
    MessageNotFoundError,
    NotAuthenticatedError,
    ModelNotReadyError,
    SessionNotFoundError,
)
from app.db.database import SessionLocal, init_db
from app.core.logging_config import setup_logging
from app.services.monitoring.monitoring_backfill import backfill_monitoring
from app.services.mood.sentiment_service import sentiment_service

settings = get_settings()

setup_logging(settings.log_level, secrets=settings.secret_values)

logger = logging.getLogger("moodgpt")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "%s starting (env=%s, llm_provider=%s, llm_configured=%s)",
        settings.app_name,
        settings.app_env,
        settings.llm_provider,
        settings.llm_configured,
    )
    init_db()  # create SQLite tables if they don't exist yet
    with SessionLocal() as db:
        backfill_monitoring(db)  # replies from before Phase 7 get a call-log row + quality checks
    logger.info("Database ready")
    if settings.load_models_on_startup:
        logger.info("Loading sentiment & emotion models (first run downloads ~250 MB)...")
        try:
            # Run the blocking load in a worker thread so the event loop isn't frozen.
            await asyncio.to_thread(sentiment_service.load_models, settings)
            logger.info("Sentiment & emotion models ready")
        except Exception:
            # Keep the API up (health, docs) and report the problem; /api/analyze
            # will answer 503 until the models load successfully.
            logger.exception("Model loading failed; analysis endpoints unavailable")
    yield
    logger.info("%s shutting down", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version="0.9.0",
    description="Emotion-aware ChatGPT-like assistant.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Error handling: map service errors to HTTP responses ----------
@app.exception_handler(ModelNotReadyError)
async def model_not_ready_handler(_: Request, __: ModelNotReadyError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Sentiment models are not available yet. Please try again shortly."},
    )


@app.exception_handler(AnalysisError)
async def analysis_error_handler(request: Request, exc: AnalysisError) -> JSONResponse:
    logger.error("Analysis failed on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Could not analyse the message."})


@app.exception_handler(LLMNotConfiguredError)
async def llm_not_configured_handler(_: Request, __: LLMNotConfiguredError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "The LLM is not configured. Add your settings to backend/.env and restart the backend."},
    )


@app.exception_handler(LLMServiceError)
async def llm_service_error_handler(_: Request, exc: LLMServiceError) -> JSONResponse:
    # user_message is written to be safe to show (no keys, no raw SDK output).
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.user_message})


@app.exception_handler(SessionNotFoundError)
async def session_not_found_handler(_: Request, __: SessionNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": "Chat session not found."})


@app.exception_handler(MessageNotFoundError)
async def message_not_found_handler(_: Request, __: MessageNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": "Message not found."})


@app.exception_handler(ConflictError)
async def conflict_handler(_: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": exc.user_message})


@app.exception_handler(NotAuthenticatedError)
async def not_authenticated_handler(_: Request, __: NotAuthenticatedError) -> JSONResponse:
    return JSONResponse(status_code=401, content={"detail": "Please log in."})


@app.exception_handler(ForbiddenError)
async def forbidden_handler(_: Request, __: ForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": "Only an admin can do this."})


@app.exception_handler(AuthError)
async def auth_error_handler(_: Request, exc: AuthError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.user_message})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log the full error server-side, return a generic message to the client
    # so stack traces / internal details never leak.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# ---------- Routes ----------
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(monitoring.router, prefix="/api")
app.include_router(checkin.router, prefix="/api")
app.include_router(files.router, prefix="/api")
app.include_router(voice.router, prefix="/api")
app.include_router(insights.router, prefix="/api")
app.include_router(important.router, prefix="/api")


@app.get("/", include_in_schema=False)
def root() -> dict:
    """Friendly landing response so opening the bare backend URL isn't a 404."""
    return {
        "message": f"{settings.app_name} API is running",
        "docs": "/docs",
        "health": "/api/health",
        "frontend": "http://localhost:5173",
    }
