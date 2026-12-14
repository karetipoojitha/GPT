"""Health-check endpoint: confirms the API is running and reports config status
without revealing any secret values."""
import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.database import get_db
from app.services.mood.sentiment_service import SentimentService, get_sentiment_service

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


def database_ok(db: Session) -> bool:
    """Run the smallest possible query to prove the SQLite file can be read."""
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("Database health check failed")
        return False


@router.get("/health")
def health(
    settings: Settings = Depends(get_settings),
    sentiment: SentimentService = Depends(get_sentiment_service),
    db: Session = Depends(get_db),
) -> dict:
    db_ok = database_ok(db)
    return {
        # "degraded": the API runs, but chats can't be saved or loaded.
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "environment": settings.app_env,
        "llm_provider": settings.llm_provider,
        "llm_configured": settings.llm_configured,
        "azure_openai_configured": settings.azure_openai_configured,
        "sentiment_model": settings.sentiment_model,
        "emotion_model": settings.emotion_model,
        "models_loaded": sentiment.is_ready,
        "database_ok": db_ok,
    }
