"""Sentiment/emotion analysis endpoint.

The route only handles HTTP: validation is done by the schema, the work is
done by the service, and errors are mapped to responses in main.py.
"""
from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user
from app.models.user import User

from app.schemas.analysis import AnalyzeRequest, AnalyzeResponse
from app.services.mood.sentiment_service import SentimentService, get_sentiment_service

router = APIRouter(tags=["analysis"])


# A plain `def` (not `async def`): model inference is CPU-bound, so FastAPI runs
# it in a worker thread and the server stays responsive to other requests.
@router.post("/analyze", response_model=AnalyzeResponse)
def analyze(
    request: AnalyzeRequest,
    service: SentimentService = Depends(get_sentiment_service),
    _: User = Depends(get_current_user),
) -> AnalyzeResponse:
    result = service.analyze(request.text)
    return AnalyzeResponse(**asdict(result))
