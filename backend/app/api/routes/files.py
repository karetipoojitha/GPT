"""Attached files: read a file's text before it's sent with a message.

    POST /api/files/read?filename=report.pdf     body: the file's raw bytes

The browser sends the file as-is (not as a form upload), so no extra package
(python-multipart) is needed. The answer is the extracted text plus a note, shown as a
chip in the message box; the browser then sends it along with the message.
Nothing is stored here: the text is saved with the message it's sent with.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool

from app.api.dependencies import get_current_user, get_request_vision
from app.core.config import get_settings
from app.models.user import User
from app.schemas.session import FileOut
from app.services.document_reader import read_document
from app.services.vision_service import VisionService

router = APIRouter(prefix="/files", tags=["files"])


# async: the body is read piece by piece, so a huge upload is stopped early instead of
# being loaded into memory first. The text extraction (blocking) runs in a worker thread.
@router.post("/read", response_model=FileOut)
async def read_file(
    request: Request,
    filename: str = Query(..., min_length=1, max_length=255),
    _: User = Depends(get_current_user),
    vision: VisionService | None = Depends(get_request_vision),
) -> FileOut:
    settings = get_settings()
    limit = settings.file_max_bytes
    too_big = HTTPException(413, detail=f"The file is too big (the limit is {limit // 1_000_000} MB).")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise too_big
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise too_big
    if not data:
        raise HTTPException(400, detail="The file is empty.")
    # Pictures (images, PDFs without text) go to the vision model: a few seconds per page.
    document = await run_in_threadpool(read_document, filename, bytes(data), settings.link_max_chars, vision)
    return FileOut.from_content(document)
