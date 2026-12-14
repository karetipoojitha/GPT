"""Reading links: finding them, safety checks, web pages, PDFs, YouTube, and the chat flow.

No real network: httpx.MockTransport plays the websites, a fake resolver plays DNS,
and a fake function plays YouTube's captions.
"""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_link_reader, get_llm_service
from app.core.config import Settings
from app.main import app
from app.models.chat import Message
from app.services.readers.link_reader import (
    LinkError, LinkReader, check_url, find_links, html_to_text, shorten, strip_links, youtube_id,
)
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import get_sentiment_service
from tests.fakes import StreamingChatModel
from tests.test_streaming import parse_sse

PUBLIC = "93.184.216.34"

ARTICLE = b"""<html><head><title>Fallback title</title>
<meta property="og:title" content="How RAG works">
<meta name="description" content="A short guide to retrieval-augmented generation.">
<script>var tracking = 1;</script><style>body{}</style></head>
<body><nav>Home | About | Login</nav>
<article><h1>How RAG works</h1>""" + b"<p>Retrieval finds relevant passages before the model answers.</p>" * 20 + b"""</article>
<footer>Copyright 2026</footer></body></html>"""


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF with real (selectable) text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def site(request: httpx.Request) -> httpx.Response:
    """The fake internet."""
    path = request.url.path
    if request.url.host == "www.youtube.com" and path == "/oembed":
        if "PRIVATEVID1" in str(request.url):
            return httpx.Response(401)
        return httpx.Response(200, json={"title": "RAG Evaluation Explained", "author_name": "Logical Lenses"})
    if path == "/article":
        return httpx.Response(200, content=ARTICLE, headers={"content-type": "text/html; charset=utf-8"})
    if path == "/paper.pdf":
        return httpx.Response(200, content=make_pdf("Faithfulness measures grounding."),
                              headers={"content-type": "application/pdf"})
    if path == "/notes.txt":
        return httpx.Response(200, text="plain notes", headers={"content-type": "text/plain"})
    if path == "/image.png":
        return httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})
    if path == "/members":
        return httpx.Response(403)
    if path == "/hop":
        return httpx.Response(302, headers={"location": "/article"})
    if path == "/to-local":
        return httpx.Response(302, headers={"location": "http://localhost/admin"})
    if path == "/loop":
        return httpx.Response(302, headers={"location": "/loop"})
    if path == "/empty-app":
        return httpx.Response(200, html="<html><body><div id='root'></div></body></html>")
    if path == "/huge":
        return httpx.Response(200, content=b"<p>" + b"x" * 300_000 + b"</p>", headers={"content-type": "text/html"})
    return httpx.Response(404)


def fake_resolve(host: str, port: int) -> list[str]:
    return {"localhost": ["127.0.0.1"], "router.home": ["192.168.1.1"], "metadata": ["169.254.169.254"],
            "sneaky.example": ["::ffff:10.0.0.5"]}.get(host, [PUBLIC])


def captions(video: str) -> tuple[str, str | None]:
    if video == "NOCAPTIONS1":
        return "", "This video has no captions, so only its title and channel are known."
    return "[0:00] A RAG system combines retrieval and generation. [1:00] Precision and recall measure retrieval.", None


@pytest.fixture
def reader():
    return LinkReader(max_chars=2_000, transport=httpx.MockTransport(site), resolve=fake_resolve, transcripts=captions)


# ---------- finding links ----------
def test_find_links_strips_trailing_punctuation_and_duplicates():
    text = "See https://a.example/x, and (https://b.example/y). Again https://a.example/x! And https://c.example"
    assert find_links(text) == ["https://a.example/x", "https://b.example/y"]
    assert find_links(text, limit=5)[-1] == "https://c.example"


def test_strip_links_leaves_only_words():
    assert strip_links("https://youtu.be/abc explain this please") == "explain this please"
    assert strip_links("https://example.com") == ""


@pytest.mark.parametrize("url, video", [
    ("https://youtu.be/7_LTU0LA374?si=q0bsLnZIlLr341pN", "7_LTU0LA374"),
    ("https://www.youtube.com/watch?v=7_LTU0LA374&t=30s", "7_LTU0LA374"),
    ("https://m.youtube.com/watch?feature=share&v=7_LTU0LA374", "7_LTU0LA374"),
    ("https://youtube.com/shorts/7_LTU0LA374", "7_LTU0LA374"),
    ("https://example.com/watch?v=7_LTU0LA374", None),
])
def test_youtube_ids(url, video):
    assert youtube_id(url) == video


def test_shorten_cuts_at_a_break():
    text, cut = shorten("word " * 100, 50)
    assert cut and text.endswith("[…]") and len(text) < 60
    assert shorten("short", 50) == ("short", False)


# ---------- safety ----------
@pytest.mark.parametrize("url", [
    "http://localhost:8000/api/users",
    "http://router.home/",
    "http://metadata/latest/",
    "http://sneaky.example/",          # IPv4 private address hidden in IPv6
    "ftp://example.com/file",
    "file:///C:/Windows/win.ini",
    "https://user:pass@example.com/",
    "https://example.com:8443/",
])
def test_unsafe_links_are_refused(url):
    with pytest.raises(LinkError):
        check_url(url, fake_resolve)


def test_public_links_are_allowed():
    check_url("https://example.com/page", fake_resolve)


def test_redirects_are_checked_too(reader):
    link = reader.read("https://example.com/to-local")
    assert not link.ok and "private or local" in link.note


def test_redirect_loops_stop(reader):
    assert "redirects too many times" in reader.read("https://example.com/loop").note


# ---------- web pages ----------
def test_html_keeps_the_article_and_drops_the_rest():
    title, text = html_to_text(ARTICLE, "utf-8")
    assert title == "How RAG works"
    assert text.startswith("A short guide to retrieval-augmented generation.")
    assert "Retrieval finds relevant passages" in text
    for junk in ["tracking", "Home | About", "Copyright"]:
        assert junk not in text


def test_reading_a_page_follows_a_safe_redirect(reader):
    link = reader.read("https://example.com/hop")
    assert link.ok and link.kind == "web" and link.url == "https://example.com/article"
    assert link.title == "How RAG works"


def test_long_pages_are_cut_and_say_so(reader):
    link = reader.read("https://example.com/huge")
    assert link.truncated and len(link.text) <= 2_010
    assert "only the first part" in link.note


def test_downloads_stop_at_the_size_limit():
    small = LinkReader(max_bytes=100_000, transport=httpx.MockTransport(site), resolve=fake_resolve)
    page = small.download("https://example.com/huge")
    assert page.cut_off and len(page.body) == 100_000


def test_javascript_only_pages_get_a_note(reader):
    link = reader.read("https://example.com/empty-app")
    assert "very little text" in link.note


@pytest.mark.parametrize("path, phrase", [
    ("/members", "needs a login"),
    ("/missing", "wasn't found"),
    ("/image.png", "can't be read"),
])
def test_unreadable_pages_explain_why(reader, path, phrase):
    link = reader.read(f"https://example.com{path}")
    assert not link.ok and phrase in link.note


def test_timeouts_become_a_note():
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    link = LinkReader(transport=httpx.MockTransport(slow), resolve=fake_resolve).read("https://example.com/")
    assert "took too long" in link.note


# ---------- PDFs and text ----------
def test_pdf_links_are_read(reader):
    link = reader.read("https://example.com/paper.pdf")
    assert link.kind == "pdf" and "Faithfulness measures grounding." in link.text


def test_text_files_are_read(reader):
    link = reader.read("https://example.com/notes.txt")
    assert link.kind == "text" and link.text == "plain notes"


# ---------- YouTube ----------
def test_youtube_gets_title_channel_and_captions(reader):
    link = reader.read("https://youtu.be/7_LTU0LA374?si=abc")
    assert link.kind == "youtube"
    assert link.title == "RAG Evaluation Explained (YouTube, by Logical Lenses)"
    assert "[1:00] Precision and recall" in link.text and link.note is None


def test_youtube_without_captions_still_has_the_title(reader):
    link = reader.read("https://youtu.be/NOCAPTIONS1")
    assert link.title.startswith("RAG Evaluation Explained") and not link.ok
    assert "no captions" in link.note


def test_private_youtube_video(reader):
    link = reader.read("https://youtu.be/PRIVATEVID1")
    assert link.title is None and "private" in link.note


def test_two_links_share_the_budget(reader):
    links = reader.read_message_links("compare https://example.com/huge and https://example.com/article")
    assert len(links) == 2 and all(len(link.text) <= 1_010 for link in links)


# ---------- in the chat ----------
@pytest.fixture
def model():
    return StreamingChatModel(received=[])


@pytest.fixture
def client(db_session, frustrated_service, model, reader):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=model)
    app.dependency_overrides[get_link_reader] = lambda: reader
    yield TestClient(app)
    app.dependency_overrides.clear()


def send(client, session_id, message):
    return parse_sse(client.post(f"/api/sessions/{session_id}/messages/stream", json={"message": message}).text)


def test_chat_reads_the_link_and_sends_it_to_the_ai(client, model, frustrated_service, db_session):
    session_id = client.post("/api/sessions").json()["id"]
    events = send(client, session_id, "https://youtu.be/7_LTU0LA374 explain what this contains")

    names = [name for name, _ in events]
    assert names[:2] == ["mood", "status"] and names[-1] == "done"
    assert events[1][1] == {"text": "Reading the link…"}

    # The mood models saw the words, not the link.
    assert frustrated_service._sentiment.calls[-1] == "explain what this contains"

    sent = model.received[-1]
    assert "## Shared links" in sent[0].content                      # system prompt rules
    assert "<linked_content" in sent[-1].content and "[1:00] Precision and recall" in sent[-1].content

    done = events[-1][1]
    assert done["user_message"]["content"] == "https://youtu.be/7_LTU0LA374 explain what this contains"
    source = done["user_message"]["sources"][0]
    assert source["kind"] == "youtube" and source["ok"] and "text" not in source
    assert db_session.query(Message).filter(Message.context.is_not(None)).count() == 1


def test_follow_up_questions_still_see_the_content(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    send(client, session_id, "https://example.com/article summarise this")
    send(client, session_id, "what does it say about retrieval?")

    sent = model.received[-1]
    assert sent[-1].content == "what does it say about retrieval?"
    assert any("<linked_content" in m.content for m in sent[1:-1])     # re-sent with the earlier message
    assert "## Shared links" in sent[0].content


def test_messages_without_links_are_unchanged(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    events = send(client, session_id, "hello there")
    assert "status" not in [name for name, _ in events]
    assert events[-1][1]["user_message"]["sources"] is None
    assert "## Shared links" not in model.received[-1][0].content


def test_unreadable_link_is_explained_not_an_error(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    events = send(client, session_id, "what is on http://router.home/settings ?")
    assert events[-1][0] == "done"
    source = events[-1][1]["user_message"]["sources"][0]
    assert not source["ok"] and "private or local" in source["note"]
    assert "private or local" in model.received[-1][-1].content       # the AI is told why


def test_link_reading_can_be_switched_off(client, model):
    app.dependency_overrides[get_link_reader] = lambda: None
    session_id = client.post("/api/sessions").json()["id"]
    events = send(client, session_id, "https://example.com/article summarise this")
    assert "status" not in [name for name, _ in events]
    assert "<linked_content" not in model.received[-1][-1].content


def test_long_earlier_replies_are_shortened_when_content_is_resent(client, model):
    session_id = client.post("/api/sessions").json()["id"]
    model.pieces = ["word " * 1000]                       # a 5,000-character reply
    send(client, session_id, "https://example.com/article summarise this")
    model.pieces = ["ok"]
    send(client, session_id, "and the main point?")

    earlier_reply = model.received[-1][-2]
    assert earlier_reply.type == "ai" and len(earlier_reply.content) < 1_600
