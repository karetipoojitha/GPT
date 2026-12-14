"""Read the text of an attached file, so MoodGPT can explain what it contains.

    .pdf                          pypdf (shared with link_reader), page by page
    .docx                         Python's own zipfile + XML: a .docx is a zip of XML files,
                                  and the text lives in word/document.xml
    .txt .md .csv .json .log      plain text (UTF-8, or the Windows encoding as a fallback)

No extra package is needed for Word files: python-docx would need lxml, a compiled
library that Smart App Control may block. defusedxml (installed with
youtube-transcript-api) parses the XML safely, so a crafted file can't use XML tricks
("billion laughs", external entities) against the server.

Like link_reader, nothing here raises for an unreadable file: the reason goes into
`note`, and the user sees it before sending.
"""
from __future__ import annotations

import zipfile
from io import BytesIO
from pathlib import PurePath

from app.services.readers.link_reader import LinkContent, LinkError, NoTextError, pdf_to_text, shorten

TEXT_EXTENSIONS = {".txt": "text", ".md": "text", ".markdown": "text", ".log": "text",
                   ".csv": "csv", ".tsv": "csv", ".json": "text"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
SUPPORTED = [".pdf", ".docx", *TEXT_EXTENSIONS, *IMAGE_TYPES]
# A .docx's XML is much bigger than its text; this only stops "zip bombs" (tiny files
# that unpack to gigabytes).
MAX_XML_BYTES = 50_000_000

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DC = "{http://purl.org/dc/elements/1.1/}"


def read_document(filename: str, data: bytes, max_chars: int, vision=None) -> LinkContent:
    """The text of one uploaded file (cut to max_chars), with a note if anything was left out.

    vision: a VisionService. With it, images are read and PDFs without text are read
    from pictures of their pages; without it, those files get a note instead.
    """
    name = PurePath(filename).name[:200] or "file"
    ext = PurePath(name).suffix.lower()
    kind = ("pdf" if ext == ".pdf" else "docx" if ext == ".docx" else "image" if ext in IMAGE_TYPES
            else TEXT_EXTENSIONS.get(ext, "file"))
    result = LinkContent(url=name, kind=kind, source="file")
    try:
        if ext == ".pdf":
            try:
                title, text, note = pdf_to_text(data, max_chars)
            except NoTextError:
                if vision is None:
                    raise
                title, (text, note) = None, vision.read_pdf_pages(data, max_chars)
        elif ext in IMAGE_TYPES:
            if vision is None:
                raise LinkError("Pictures can't be read (VISION_MODEL isn't set in backend/.env).")
            from app.services.readers.vision_service import PICTURE_NOTE

            title, text, note = None, vision.read_image(data, IMAGE_TYPES[ext]), PICTURE_NOTE
        elif ext == ".docx":
            title, text, note = docx_to_text(data)
        elif ext in TEXT_EXTENSIONS:
            title, text, note = None, decode_text(data), None
        elif ext == ".doc":
            raise LinkError("Old Word files (.doc) can't be read. Save it as .docx or PDF and attach that.")
        else:
            raise LinkError(f"This kind of file can't be read. Supported: {', '.join(SUPPORTED)}.")
    except LinkError as exc:
        result.note = str(exc)
        return result

    text, truncated = shorten(text.strip(), max_chars)
    if not text:
        result.note = "The file has no text in it."
        return result
    if truncated:
        note = " ".join(n for n in (note, "It's long, so only the first part was read.") if n)
    result.title, result.text, result.truncated, result.note = title, text, truncated, note
    return result


def decode_text(data: bytes) -> str:
    """Text files are usually UTF-8; older Windows files use the Windows-1252 encoding."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def docx_to_text(data: bytes) -> tuple[str | None, str, str | None]:
    """(title, text, note) of a Word file: headings as Markdown (#), lists as "- ", tables as rows."""
    from defusedxml.ElementTree import fromstring
    from defusedxml.common import DefusedXmlException
    from xml.etree.ElementTree import ParseError

    try:
        with zipfile.ZipFile(BytesIO(data)) as package:
            info = package.getinfo("word/document.xml")
            if info.file_size > MAX_XML_BYTES:
                raise LinkError("The Word file is too big to read.")
            root = fromstring(package.read(info))
            title = None
            if "docProps/core.xml" in package.namelist():
                core = fromstring(package.read("docProps/core.xml"))
                found = core.find(f"{DC}title")
                title = found.text.strip() if found is not None and found.text and found.text.strip() else None
    except (zipfile.BadZipFile, KeyError) as exc:
        raise LinkError("This isn't a valid Word (.docx) file.") from exc
    except (ParseError, DefusedXmlException) as exc:
        raise LinkError("The Word file couldn't be read (it may be damaged).") from exc

    body = root.find(f"{W}body")
    lines: list[str] = []
    for element in body if body is not None else []:
        if element.tag == f"{W}p":
            lines.append(_paragraph(element))
        elif element.tag == f"{W}tbl":
            for row in element.iter(f"{W}tr"):
                cells = [" ".join(_paragraph(p) for p in cell.iter(f"{W}p")).strip() for cell in row.findall(f"{W}tc")]
                lines.append(" | ".join(cells))
    text = "\n".join(line for line in lines if line.strip())
    return title, text, None


def _paragraph(p) -> str:
    """One Word paragraph as text, marking headings and list items."""
    parts = []
    for node in p.iter():
        if node.tag == f"{W}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{W}tab":
            parts.append("\t")
        elif node.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    text = "".join(parts).strip()
    if not text:
        return ""
    props = p.find(f"{W}pPr")
    if props is not None:
        style = props.find(f"{W}pStyle")
        name = (style.get(f"{W}val") or "") if style is not None else ""
        if name.lower().startswith("heading") and name[-1:].isdigit():
            return f"{'#' * min(int(name[-1]), 6)} {text}"
        if name.lower() == "title":
            return f"# {text}"
        if props.find(f"{W}numPr") is not None:
            return f"- {text}"
    return text
