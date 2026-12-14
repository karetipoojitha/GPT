"""Attached files: reading PDF / Word / text / CSV, the upload endpoint, and the chat flow."""
import zipfile
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_link_reader, get_llm_service
from app.core.config import Settings, get_settings
from app.main import app
from app.services.readers.document_reader import decode_text, read_document
from app.services.readers.link_reader import LinkReader
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import get_sentiment_service
from tests.fakes import StreamingChatModel
from tests.test_link_reader import captions, fake_resolve, make_pdf, site
from tests.test_streaming import parse_sse

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def para(text, style=None, numbered=False):
    props = ""
    if style or numbered:
        props = "<w:pPr>" + (f'<w:pStyle w:val="{style}"/>' if style else "") + \
                ("<w:numPr><w:numId w:val=\"1\"/></w:numPr>" if numbered else "") + "</w:pPr>"
    return f"<w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p>"


def make_docx(body: str, title: str | None = "Quarterly plan", raw_document: str | None = None) -> bytes:
    document = raw_document or f'<?xml version="1.0"?><w:document {W_NS}><w:body>{body}</w:body></w:document>'
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", document)
        if title:
            z.writestr("docProps/core.xml",
                       '<?xml version="1.0"?><cp:coreProperties xmlns:cp="x" '
                       f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title></cp:coreProperties>')
    return out.getvalue()


SAMPLE_DOCX = make_docx(
    para("Plan for Q1", style="Heading1")
    + para("We will focus on customer support.")
    + para("Hire two people", numbered=True)
    + para("Answer within a day", numbered=True)
    + '<w:tbl><w:tr><w:tc>' + para("Month") + '</w:tc><w:tc>' + para("Goal") + '</w:tc></w:tr>'
    + '<w:tr><w:tc>' + para("January") + '</w:tc><w:tc>' + para("Hiring") + '</w:tc></w:tr></w:tbl>'
)


# ---------- reading files ----------
def test_word_files_keep_headings_lists_and_tables():
    doc = read_document("plan.docx", SAMPLE_DOCX, 10_000)
    assert doc.ok and doc.kind == "docx" and doc.source == "file" and doc.title == "Quarterly plan"
    assert doc.text.splitlines() == [
        "# Plan for Q1", "We will focus on customer support.", "- Hire two people", "- Answer within a day",
        "Month | Goal", "January | Hiring",
    ]


def test_pdf_files_are_read():
    doc = read_document("paper.pdf", make_pdf("Faithfulness measures grounding."), 10_000)
    assert doc.kind == "pdf" and "Faithfulness measures grounding." in doc.text


def test_text_and_csv_files():
    assert read_document("notes.md", "# Notes\nfirst".encode(), 1_000).text == "# Notes\nfirst"
    csv = read_document("sales.csv", b"month,total\njan,10\n", 1_000)
    assert csv.kind == "csv" and "jan,10" in csv.text


def test_text_encodings():
    assert decode_text("café ☕".encode("utf-8-sig")) == "café ☕"
    assert decode_text("café".encode("cp1252")) == "café"     # older Windows files


def test_long_files_are_cut_and_say_so():
    doc = read_document("long.txt", ("word " * 5_000).encode(), 1_000)
    assert doc.truncated and len(doc.text) <= 1_010 and "only the first part" in doc.note


@pytest.mark.parametrize("name, data, phrase", [
    ("old.doc", b"\xd0\xcf\x11\xe0", "Old Word files"),
    ("sheet.xlsx", b"PK", "can't be read. Supported"),
    ("photo.png", b"\x89PNG", "can't be read"),
    ("fake.docx", b"not a zip", "isn't a valid Word"),
    ("empty.txt", b"   ", "no text"),
    ("scan.pdf", b"%PDF-1.4 nonsense", "couldn't be opened"),
])
def test_unreadable_files_explain_why(name, data, phrase):
    doc = read_document(name, data, 1_000)
    assert not doc.ok and phrase in doc.note


def test_xml_tricks_in_word_files_are_refused():
    # "Billion laughs": entities that expand to gigabytes. defusedxml refuses entities.
    bomb = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>'
            f'<w:document {W_NS}><w:body><w:p><w:r><w:t>&lol2;</w:t></w:r></w:p></w:body></w:document>')
    doc = read_document("bomb.docx", make_docx("", raw_document=bomb), 1_000)
    assert not doc.ok and "couldn't be read" in doc.note


def test_file_names_are_cleaned():
    assert read_document("C:\\Users\\me\\..\\secret\\notes.txt", b"hi", 100).url == "notes.txt"


# ---------- upload endpoint ----------
@pytest.fixture
def model():
    return StreamingChatModel(received=[])


@pytest.fixture
def client(db_session, frustrated_service, model):
    reader = LinkReader(max_chars=2_000, transport=httpx.MockTransport(site), resolve=fake_resolve, transcripts=captions)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=model)
    app.dependency_overrides[get_link_reader] = lambda: reader
    yield TestClient(app)
    app.dependency_overrides.clear()


def upload(client, name, data):
    return client.post("/api/files/read", params={"filename": name}, content=data,
                       headers={"Content-Type": "application/octet-stream"})


def test_upload_returns_the_text(client):
    body = upload(client, "plan.docx", SAMPLE_DOCX).json()
    assert body["ok"] and body["name"] == "plan.docx" and body["kind"] == "docx"
    assert "- Hire two people" in body["text"]


def test_unsupported_upload_is_a_note_not_an_error(client):
    response = upload(client, "photo.png", b"\x89PNG")
    assert response.status_code == 200 and not response.json()["ok"]


def test_upload_limits(client, monkeypatch):
    assert upload(client, "empty.txt", b"").status_code == 400
    monkeypatch.setattr(get_settings(), "file_max_bytes", 1_000)
    response = upload(client, "big.txt", b"x" * 2_000)
    assert response.status_code == 413 and "too big" in response.json()["detail"]


def test_upload_needs_login(client):
    from app.api.dependencies import get_current_user

    app.dependency_overrides.pop(get_current_user)
    assert upload(client, "a.txt", b"hi").status_code == 401


# ---------- in the chat ----------
def file_payload(client, name, data):
    body = upload(client, name, data).json()
    return {k: body[k] for k in ("name", "kind", "title", "text", "truncated", "note")}


def send(client, session_id, message, files=None):
    payload = {"message": message, "files": files or []}
    return parse_sse(client.post(f"/api/sessions/{session_id}/messages/stream", json=payload).text)


def test_attached_file_goes_to_the_ai_and_is_listed(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    events = send(client, session_id, "Explain what this file contains.", [file_payload(client, "plan.docx", SAMPLE_DOCX)])

    assert "status" not in [name for name, _ in events]          # already read: no "Reading the link…"
    sent = model.received[-1][-1].content
    assert 'file="plan.docx" type="docx"' in sent and "- Hire two people" in sent
    source = events[-1][1]["user_message"]["sources"][0]
    assert source == {"url": "plan.docx", "kind": "docx", "title": "Quarterly plan", "ok": True,
                      "truncated": False, "note": None, "source": "file"}


def test_follow_up_and_regenerate_keep_the_file(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    send(client, session_id, "Summarise this.", [file_payload(client, "plan.docx", SAMPLE_DOCX)])
    done = send(client, session_id, "What happens in January?")[-1][1]
    assert any("- Hire two people" in m.content for m in model.received[-1][1:-1])

    reply_id = done["assistant_message"]["id"]
    client.post(f"/api/sessions/{session_id}/messages/{reply_id}/redo/stream", json={})
    # The redone message is the follow-up (no file of its own): the file still reaches the AI from memory.
    assert any("- Hire two people" in m.content for m in model.received[-1])


def test_regenerating_the_message_with_the_file_keeps_it(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    done = send(client, session_id, "Summarise this.", [file_payload(client, "plan.docx", SAMPLE_DOCX)])[-1][1]
    reply_id = done["assistant_message"]["id"]
    events = parse_sse(client.post(f"/api/sessions/{session_id}/messages/{reply_id}/redo/stream",
                                   json={"message": "Summarise this in one line."}).text)
    assert "- Hire two people" in model.received[-1][-1].content
    assert events[-1][1]["user_message"]["sources"][0]["source"] == "file"


def test_files_and_links_share_the_budget(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    big = file_payload(client, "long.txt", ("word " * 3_000).encode())
    events = send(client, session_id, "compare with https://example.com/article", [big])
    sources = events[-1][1]["user_message"]["sources"]
    assert [s["source"] for s in sources] == ["file", "link"]
    assert sources[0]["truncated"]                                       # cut to its share
    sent = model.received[-1][-1].content
    assert sent.count("<linked_content") == 2


def test_at_most_two_files(client):
    session_id = client.post("/api/sessions").json()["id"]
    one = {"name": "a.txt", "kind": "text", "text": "hi"}
    response = client.post(f"/api/sessions/{session_id}/messages/stream",
                           json={"message": "hi", "files": [one, one, one]})
    assert response.status_code == 422


class TooBigOnceModel(StreamingChatModel):
    """Answers 413 (request too large) to the first big request, like Groq's free plan."""

    rejected: int = 0

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        size = len(messages[-1].content)   # the message with its attached content
        if size > 6_000:
            self.rejected += 1
            request = httpx.Request("POST", "https://example.test")
            raise __import__("openai").APIStatusError(
                "Request too large", response=httpx.Response(413, request=request), body=None)
        yield from super()._stream(messages, stop, run_manager, **kwargs)


def test_too_big_request_is_retried_with_half_the_content(client, db_session):
    model = TooBigOnceModel(received=[])
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=model)
    session_id = client.post("/api/sessions").json()["id"]
    big = {"name": "long.txt", "kind": "text", "text": "word " * 1_800}     # 9,000 characters
    events = send(client, session_id, "Summarise this.", [big])

    assert events[-1][0] == "done" and model.rejected == 1
    source = events[-1][1]["user_message"]["sources"][0]
    assert source["truncated"] and "first part" in source["note"]
    assert len(model.received[-1][-1].content) < 6_000


def test_still_too_big_after_halving_is_a_clear_error(client):
    model = TooBigOnceModel(received=[])
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=model)
    session_id = client.post("/api/sessions").json()["id"]
    huge = {"name": "huge.txt", "kind": "text", "text": "word " * 6_000}    # 30,000 characters
    events = send(client, session_id, "Summarise this.", [huge])
    assert events[-1][0] == "error" and events[-1][1]["status"] == 413 and model.rejected == 2
    assert "too long" in events[-1][1]["detail"]


def test_pdf_with_only_pictures_explains_why():
    doc = read_document("Neo4j notes.pdf", make_pdf(""), 1_000)
    assert not doc.ok and "pictures of text" in doc.note


def test_unreadable_file_reaches_the_ai_with_its_reason(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    failed = file_payload(client, "scan.pdf", make_pdf(""))
    events = send(client, session_id, "what this pdf contain", [failed])

    sent = model.received[-1][-1].content
    assert 'file="scan.pdf"' in sent and "(nothing could be read)" in sent and "pictures of text" in sent
    assert "never ask the user to upload" in model.received[-1][0].content
    source = events[-1][1]["user_message"]["sources"][0]
    assert not source["ok"] and "pictures of text" in source["note"]
