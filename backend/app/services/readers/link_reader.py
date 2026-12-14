"""Read the links in a message, so MoodGPT can explain what they contain.

    web page  ─► download (safely) ─► BeautifulSoup keeps the readable text
    PDF link  ─► download (safely) ─► pypdf extracts the text, page by page
    YouTube   ─► title + channel (YouTube's oEmbed service, no key needed)
                 + captions (youtube-transcript-api), with a [m:ss] mark every minute

Safety: the backend opens these links itself, so a link could point at an address
inside the user's own network (a router, the MoodGPT backend, another computer). Every
address a link (or a redirect) leads to is looked up first, and anything that isn't a
public internet address is refused. Only http/https on the normal ports is allowed,
downloads stop after a size limit, and slow sites time out.

The text is cut to a limit (LINK_MAX_CHARS) so the AI request stays within the
LLM plan's tokens-per-minute limit; `truncated` tells the AI that it only saw the start.
Nothing here raises for an unreadable link: the problem is put in `note`, so the AI
can tell the user plainly instead of guessing.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
from collections.abc import Callable
from dataclasses import asdict, dataclass
from io import BytesIO
from urllib.parse import urlencode, urljoin, urlsplit

import httpx

logger = logging.getLogger(__name__)

URL_PATTERN = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
YOUTUBE_ID = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/|embed/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})",
    re.IGNORECASE,
)
USER_AGENT = "Mozilla/5.0 (compatible; MoodGPT link reader)"
MAX_REDIRECTS = 4
TEXT_TYPES = ("text/plain", "text/markdown", "text/csv", "application/json")


@dataclass
class LinkContent:
    """What was read from one link. Saved with the message (JSON), so follow-up
    questions can use it and the UI can list the sources."""

    url: str                      # the link, or the file name for an attached file
    kind: str                     # "web" | "youtube" | "pdf" | "text" | "docx" | "csv"
    title: str | None = None
    text: str = ""
    truncated: bool = False       # only the start was kept
    note: str | None = None       # a problem or caveat to pass on to the user
    source: str = "link"          # "link" (read from a URL) or "file" (attached by the user)

    @property
    def ok(self) -> bool:
        return bool(self.text)

    def to_dict(self) -> dict:
        return asdict(self) | {"ok": self.ok}

    @classmethod
    def from_dict(cls, data: dict) -> LinkContent:
        return cls(**{k: data.get(k) for k in ("url", "kind", "title", "note")},
                   text=data.get("text") or "", truncated=bool(data.get("truncated")),
                   source=data.get("source") or "link")


class LinkError(Exception):
    """A link that can't be read; the message is safe to show to the user."""


class NoTextError(LinkError):
    """A PDF with no text inside (only pictures of it): a vision model can still read it."""


def find_links(text: str, limit: int = 2) -> list[str]:
    """The first `limit` different http(s) links in a message."""
    found: list[str] = []
    for match in URL_PATTERN.findall(text):
        url = match.rstrip(".,;:!?)]}'\"")   # punctuation after a link isn't part of it
        if url not in found:
            found.append(url)
    return found[:limit]


def strip_links(text: str) -> str:
    """The message without its links: links say nothing about the user's mood."""
    return " ".join(URL_PATTERN.sub(" ", text).split())


def youtube_id(url: str) -> str | None:
    match = YOUTUBE_ID.search(url)
    return match.group(1) if match else None


def shorten(text: str, limit: int) -> tuple[str, bool]:
    """Cut text to about `limit` characters at a line or word break."""
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    for sep in ("\n", " "):
        pos = cut.rfind(sep)
        if pos > limit * 0.8:
            cut = cut[:pos]
            break
    return cut.rstrip() + " […]", True


# ---------- safe downloading ----------
Resolver = Callable[[str, int], list[str]]


def resolve_host(host: str, port: int) -> list[str]:
    """Every IP address a host name points to."""
    return list({info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})


def check_url(url: str, resolve: Resolver = resolve_host) -> None:
    """Refuse links that aren't plain public web addresses (raises LinkError)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise LinkError("Only http and https links can be opened.")
    if parts.username or parts.password:
        raise LinkError("Links with a user name or password in them aren't opened.")
    try:
        port = parts.port
    except ValueError as exc:
        raise LinkError("The link's address isn't valid.") from exc
    if port not in (None, 80, 443):
        raise LinkError("Only links on the normal web ports (80 and 443) are opened.")
    try:
        addresses = resolve(parts.hostname, port or (443 if parts.scheme == "https" else 80))
    except (OSError, UnicodeError) as exc:
        raise LinkError("That website's address couldn't be found.") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise LinkError("That link points to a private or local network address, which MoodGPT doesn't open.")


@dataclass
class Download:
    url: str                # after redirects
    content_type: str       # e.g. "text/html"
    charset: str | None
    body: bytes
    cut_off: bool           # bigger than the size limit; only the start was downloaded


class LinkReader:
    def __init__(
        self,
        max_chars: int = 12_000,
        max_bytes: int = 5_000_000,
        timeout: float = 10.0,
        max_links: int = 2,
        transport: httpx.BaseTransport | None = None,   # tests pass a fake network here
        resolve: Resolver = resolve_host,
        transcripts: Callable[[str], tuple[str, str | None]] | None = None,
    ) -> None:
        self.max_chars = max_chars
        self.max_bytes = max_bytes
        self.timeout = timeout
        self.max_links = max_links
        self._transport = transport
        self._resolve = resolve
        self._transcripts = transcripts or fetch_transcript

    def read_message_links(self, message: str) -> list[LinkContent]:
        """Read every link in a message (up to max_links), sharing the text budget."""
        urls = find_links(message, self.max_links)
        budget = self.max_chars // max(len(urls), 1)
        return [self.read(url, budget) for url in urls]

    def read(self, url: str, max_chars: int | None = None, vision=None) -> LinkContent:
        """vision: a VisionService, to read PDFs without text and image links (optional)."""
        limit = max_chars or self.max_chars
        try:
            if (video := youtube_id(url)) is not None:
                return self._read_youtube(url, video, limit)
            return self._read_page(url, limit, vision)
        except LinkError as exc:
            return LinkContent(url=url, kind="youtube" if youtube_id(url) else "web", note=str(exc))
        except Exception:  # noqa: BLE001  (an odd page must never break the chat)
            logger.exception("Reading a link failed")
            return LinkContent(url=url, kind="web", note="Something went wrong while reading this link.")

    # ---------- downloading ----------
    def download(self, url: str) -> Download:
        """GET a URL, checking every redirect target, and stop at max_bytes."""
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf,text/plain;q=0.9,*/*;q=0.5"}
        with httpx.Client(timeout=self.timeout, follow_redirects=False, transport=self._transport) as client:
            for _ in range(MAX_REDIRECTS + 1):
                check_url(url, self._resolve)
                try:
                    with client.stream("GET", url, headers=headers) as response:
                        if response.is_redirect and "location" in response.headers:
                            url = urljoin(url, response.headers["location"])
                            continue
                        _raise_for_status(response.status_code)
                        body, cut_off = bytearray(), False
                        for chunk in response.iter_bytes():
                            body.extend(chunk)
                            if len(body) >= self.max_bytes:
                                cut_off = True
                                break
                        mime = response.headers.get("content-type", "")
                        return Download(
                            url=str(response.url),
                            content_type=mime.split(";")[0].strip().lower(),
                            charset=response.charset_encoding,
                            body=bytes(body[: self.max_bytes]),
                            cut_off=cut_off,
                        )
                except httpx.TimeoutException as exc:
                    raise LinkError("The website took too long to respond.") from exc
                except httpx.HTTPError as exc:
                    raise LinkError("The website couldn't be reached.") from exc
        raise LinkError("The link redirects too many times.")

    # ---------- web pages, PDFs, text files ----------
    def _read_page(self, url: str, limit: int, vision=None) -> LinkContent:
        page = self.download(url)
        is_pdf = page.content_type == "application/pdf" or (
            page.content_type in ("", "application/octet-stream") and page.body[:5] == b"%PDF-"
        )
        if is_pdf:
            if page.cut_off:
                raise LinkError("The PDF is too big to read (over 5 MB).")
            try:
                title, text, note = pdf_to_text(page.body, limit)
            except NoTextError:
                if vision is None:
                    raise
                title, (text, note) = None, vision.read_pdf_pages(page.body, limit)
            kind = "pdf"
        elif page.content_type in ("image/png", "image/jpeg", "image/webp"):
            if vision is None:
                raise LinkError("Pictures can't be read (VISION_MODEL isn't set in backend/.env).")
            if page.cut_off:
                raise LinkError("The picture is too big to read.")
            from app.services.readers.vision_service import PICTURE_NOTE

            title, text, note, kind = None, vision.read_image(page.body, page.content_type), PICTURE_NOTE, "image"
        elif page.content_type in ("text/html", "application/xhtml+xml", ""):
            title, text = html_to_text(page.body, page.charset)
            note = None
            if len(text) < 300:
                note = ("This page shows very little text without JavaScript or a login, "
                        "so only a small part of it could be read.")
            kind = "web"
        elif page.content_type in TEXT_TYPES or page.content_type.startswith("text/"):
            title, text, note, kind = None, page.body.decode(page.charset or "utf-8", "replace"), None, "text"
        else:
            raise LinkError(f"This kind of file ({page.content_type}) can't be read; web pages, PDFs, pictures and text files can.")

        text, truncated = shorten(text.strip(), limit)
        if truncated:
            note = _join(note, "This is long, so only the first part was read.")
        return LinkContent(url=page.url, kind=kind, title=title, text=text, truncated=truncated, note=note)

    # ---------- YouTube ----------
    def _read_youtube(self, url: str, video: str, limit: int) -> LinkContent:
        title, note = None, None
        oembed = "https://www.youtube.com/oembed?" + urlencode(
            {"url": f"https://www.youtube.com/watch?v={video}", "format": "json"}
        )
        try:
            info = json.loads(self.download(oembed).body)
            title = f"{info.get('title')} (YouTube, by {info.get('author_name')})"
        except LinkError as exc:
            note = "The video's title couldn't be loaded (it may be private, removed or age-restricted)."
            logger.info("YouTube oEmbed failed: %s", exc)
        except ValueError:
            note = "The video's title couldn't be loaded."

        text, transcript_note = self._transcripts(video)
        note = _join(note, transcript_note)
        text, truncated = shorten(text, limit)
        if truncated:
            note = _join(note, f"The video is long, so only its captions up to about {last_mark(text)} were read.")
        return LinkContent(url=url, kind="youtube", title=title, text=text, truncated=truncated, note=note)


def _raise_for_status(status: int) -> None:
    if status < 400:
        return
    if status in (401, 403):
        raise LinkError("This page needs a login or blocks automatic reading.")
    if status == 404:
        raise LinkError("The page wasn't found (404).")
    if status == 429:
        raise LinkError("The website is limiting requests right now; try again later.")
    raise LinkError(f"The website answered with an error ({status}).")


def _join(*notes: str | None) -> str | None:
    return " ".join(n for n in notes if n) or None


# ---------- extracting text ----------
DROP_TAGS = ["script", "style", "noscript", "svg", "nav", "footer", "header", "aside",
             "form", "iframe", "template", "button", "dialog"]
BLOCK_TAGS = ["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th", "pre",
              "blockquote", "section", "article", "dd", "dt", "figcaption", "caption", "table", "ul", "ol"]


def html_to_text(html: bytes, charset: str | None = None) -> tuple[str | None, str]:
    """(title, readable text) of an HTML page: menus, scripts and footers are dropped."""
    from bs4 import BeautifulSoup   # imported here so the app starts even without it

    soup = BeautifulSoup(html, "html.parser", from_encoding=charset)
    title = None
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        title = og["content"].strip()
    elif soup.title and soup.title.string:
        title = soup.title.string.strip()
    meta = soup.find("meta", attrs={"name": "description"})
    description = meta.get("content", "").strip() if meta else ""

    for tag in soup(DROP_TAGS):
        tag.decompose()
    body = soup.body or soup
    # Prefer the main article when the page marks it (and it isn't nearly empty).
    main = soup.find("article") or soup.find("main") or soup.find(attrs={"role": "main"})
    root = main if main is not None and len(main.get_text(strip=True)) > 500 else body

    # New lines only after block elements (paragraphs, headings, list items...), so links
    # and bold words inside a sentence stay part of it.
    for br in root.find_all("br"):
        br.replace_with("\n")
    for block in root.find_all(BLOCK_TAGS):
        block.append("\n")
    lines = (" ".join(line.split()) for line in root.get_text().splitlines())
    text = "\n".join(line for line in lines if line)
    if description and description not in text[:2000]:
        text = f"{description}\n\n{text}"
    return title, text


def pdf_to_text(data: bytes, limit: int) -> tuple[str | None, str, str | None]:
    """(title, text, note) of a PDF, reading pages only until the limit is reached."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise LinkError("The PDF is password-protected.")
        pages = reader.pages
        title = (reader.metadata.title if reader.metadata else None) or None
        parts, read = [], 0
        for page in pages:
            parts.append(page.extract_text() or "")
            read += 1
            if sum(len(p) for p in parts) >= limit:
                break
    except PdfReadError as exc:
        raise LinkError("The PDF couldn't be opened (it may be damaged).") from exc

    text = "\n\n".join(p.strip() for p in parts if p.strip())
    if not text:
        raise NoTextError(
            "This PDF contains only pictures of text, not text itself (for example a scan, a photo, or a "
            "screenshot saved with \"Print to PDF\"), so there is nothing MoodGPT can read in it."
        )
    note = f"Read pages 1–{read} of {len(pages)}." if read < len(pages) else None
    return title, text, note


def fetch_transcript(video: str) -> tuple[str, str | None]:
    """(captions text with a [m:ss] mark about every minute, note). English first, else any language."""
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import (
        CouldNotRetrieveTranscript, IpBlocked, NoTranscriptFound, RequestBlocked, TranscriptsDisabled,
        VideoUnavailable,
    )

    try:
        available = YouTubeTranscriptApi().list(video)
        try:
            transcript = available.find_transcript(["en", "en-US", "en-GB"])
        except NoTranscriptFound:
            transcript = next(iter(available))
        fetched = transcript.fetch()
    except (TranscriptsDisabled, NoTranscriptFound, StopIteration):
        return "", "This video has no captions, so only its title and channel are known."
    except VideoUnavailable:
        return "", "The video is unavailable (private or removed)."
    except (RequestBlocked, IpBlocked):
        return "", "YouTube refused to share the captions right now; try again later."
    except CouldNotRetrieveTranscript:
        return "", "The captions couldn't be loaded."

    lines, next_mark = [], 0.0
    for snippet in fetched.snippets:
        if snippet.start >= next_mark:
            lines.append(f"\n[{int(snippet.start // 60)}:{int(snippet.start % 60):02d}]")
            next_mark = snippet.start + 60
        lines.append(" ".join(snippet.text.split()))
    note = None if transcript.language_code.startswith("en") else f"The captions are in {transcript.language}."
    return " ".join(lines).strip(), note


def last_mark(text: str) -> str:
    """The last [m:ss] mark in captions text, e.g. "25:03" (for "read up to about...")."""
    marks = re.findall(r"\[(\d+:\d{2})\]", text)
    return marks[-1] if marks else "the start"
