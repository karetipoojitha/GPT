"""Reading pictures: images and PDFs without text, with a fake vision model (no network)."""
import struct
import zlib
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_link_reader, get_llm_service, get_vision_service
from app.core.config import Settings
from app.core.exceptions import LLMServiceError
from app.main import app
from app.services.readers.document_reader import read_document
from app.services.readers.link_reader import LinkReader
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import get_sentiment_service
from app.services.readers.vision_service import PICTURE_NOTE, VisionService, encode_png, render_pdf_pages
from tests.fakes import FailingChatModel, RecordingChatModel, StreamingChatModel
from tests.test_link_reader import fake_resolve, make_pdf
from tests.test_streaming import parse_sse

CERTIFICATE = "# Certificate of Completion\nAwarded to A. Student\nPicture: a logo at the top."
TINY_PNG = encode_png(2, 1, b"\xff\x00\x00\x00\xff\x00", 6)


def blank_pdf(pages: int) -> bytes:
    """A PDF whose pages hold no text at all (like a scan)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(612, 792)
    out = BytesIO()
    pdf.save(out)
    pdf.close()
    return out.getvalue()


@pytest.fixture
def eyes():
    return RecordingChatModel(reply=CERTIFICATE, received=[])


@pytest.fixture
def vision(eyes):
    return VisionService(Settings(vision_max_pages=2), chat_model=eyes)


def image_part(messages):
    return next(p for p in messages[-1].content if p["type"] == "image_url")["image_url"]["url"]


# ---------- drawing ----------
def test_png_files_are_valid():
    assert TINY_PNG.startswith(b"\x89PNG\r\n\x1a\n")
    length, tag = struct.unpack(">I4s", TINY_PNG[8:16])
    width, height = struct.unpack(">II", TINY_PNG[16:24])
    assert (tag, width, height) == (b"IHDR", 2, 1)
    idat = TINY_PNG.index(b"IDAT")
    size = struct.unpack(">I", TINY_PNG[idat - 4: idat])[0]
    assert zlib.decompress(TINY_PNG[idat + 4: idat + 4 + size]) == b"\x00\xff\x00\x00\x00\xff\x00"


def test_pdf_pages_are_drawn_as_pictures():
    images, total = render_pdf_pages(blank_pdf(3), max_pages=2)
    assert total == 3 and len(images) == 2 and all(i.startswith(b"\x89PNG") for i in images)


# ---------- reading files ----------
def test_pdf_without_text_is_read_from_pictures(vision, eyes):
    doc = read_document("certificate.pdf", make_pdf(""), 10_000, vision)
    assert doc.ok and doc.kind == "pdf"
    assert doc.text == f"[Page 1]\n{CERTIFICATE}" and doc.note == PICTURE_NOTE
    assert image_part(eyes.received[0]).startswith("data:image/png;base64,")


def test_long_pdfs_say_which_pages_were_read(vision, eyes):
    doc = read_document("scan.pdf", blank_pdf(5), 10_000, vision)
    assert len(eyes.received) == 2 and "[Page 2]" in doc.text
    assert doc.note.startswith("Read pages 1–2 of 5 from pictures.")


def test_pdfs_with_text_dont_use_the_vision_model(vision, eyes):
    assert read_document("paper.pdf", make_pdf("Real text."), 10_000, vision).text == "Real text."
    assert eyes.received == []


def test_images_are_read(vision, eyes):
    doc = read_document("screenshot.png", TINY_PNG, 10_000, vision)
    assert doc.ok and doc.kind == "image" and doc.text == CERTIFICATE and doc.note == PICTURE_NOTE
    assert image_part(eyes.received[0]).startswith("data:image/png;base64,")
    read_document("photo.JPG", b"\xff\xd8\xff small", 10_000, vision)
    assert image_part(eyes.received[1]).startswith("data:image/jpeg;base64,")


def test_without_a_vision_model_pictures_explain_why():
    assert "pictures of text" in read_document("scan.pdf", make_pdf(""), 1_000).note
    assert "VISION_MODEL" in read_document("shot.png", TINY_PNG, 1_000).note


def test_huge_pictures_are_refused(vision, eyes):
    doc = read_document("huge.png", b"\x89PNG" + b"0" * 3_000_001, 1_000, vision)
    assert not doc.ok and "too large" in doc.note and eyes.received == []


def test_vision_errors_become_notes_and_are_logged():
    logged = []
    broken = VisionService(
        Settings(), chat_model=FailingChatModel(error=LLMServiceError("Rate limit", status_code=429, error_type="RateLimit")),
        log_call=logged.append,
    )
    doc = read_document("shot.png", TINY_PNG, 1_000, broken)
    assert not doc.ok and doc.note.startswith("The picture couldn't be read")
    assert [(c.kind, c.status) for c in logged] == [("vision", "error")]


def test_image_links_are_read(vision):
    def web(request):
        return httpx.Response(200, headers={"Content-Type": "image/png"}, content=TINY_PNG)

    reader = LinkReader(transport=httpx.MockTransport(web), resolve=fake_resolve)
    link = reader.read("https://example.com/chart.png", 5_000, vision)
    assert link.ok and link.kind == "image" and link.text == CERTIFICATE
    assert not reader.read("https://example.com/chart.png", 5_000).ok       # no vision model


# ---------- through the API ----------
@pytest.fixture
def client(db_session, frustrated_service, vision):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=StreamingChatModel(received=[]))
    app.dependency_overrides[get_link_reader] = lambda: None
    app.dependency_overrides[get_vision_service] = lambda: vision
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_upload_reads_pictures_and_monitoring_counts_them(client):
    body = client.post("/api/files/read", params={"filename": "certificate.pdf"}, content=make_pdf(""),
                       headers={"Content-Type": "application/octet-stream"}).json()
    assert body["ok"] and "Certificate of Completion" in body["text"]

    calls = client.get("/api/monitoring").json()["calls"]
    assert calls["vision_calls"] == 1 and calls["vision_tokens"] == 150 and calls["total"] == 0


def test_picture_text_is_marked_for_the_chat_model(client):
    body = client.post("/api/files/read", params={"filename": "shot.png"}, content=TINY_PNG,
                       headers={"Content-Type": "application/octet-stream"}).json()
    session_id = client.post("/api/sessions").json()["id"]
    file = {k: body[k] for k in ("name", "kind", "title", "text", "truncated", "note")}
    events = parse_sse(client.post(f"/api/sessions/{session_id}/messages/stream",
                                   json={"message": "What is this?", "files": [file]}).text)
    assert events[-1][0] == "done"
    assert events[-1][1]["user_message"]["sources"][0]["kind"] == "image"
