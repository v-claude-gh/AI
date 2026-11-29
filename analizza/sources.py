# SPDX-License-Identifier: GPL-3.0-or-later
"""Turn a URL, a PDF, an HTML page or a text file into plain text."""

import io
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

# Below this many characters a web page probably needs JavaScript to show its
# text, and is rendered again with the headless browser.
MIN_PAGE_CHARS = 2000
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) analizza/1.0"


class SourceError(Exception):
    """The document cannot be read; the message is for the user."""


@dataclass
class Document:
    title: str
    text: str
    origin: str
    kind: str  # "web", "web (browser)", "pdf", "html", "text"


def load(source, browser=True, timeout=60):
    if re.match(r"https?://", source, re.I):
        return _load_url(source, browser, timeout)
    if not os.path.isfile(source):
        raise SourceError(f"file non trovato: {source}")
    with open(source, "rb") as f:
        data = f.read()
    name = os.path.basename(source)
    if data[:5] == b"%PDF-" or source.lower().endswith(".pdf"):
        return Document(name, _pdf_text(data), os.path.abspath(source), "pdf")
    if source.lower().endswith((".html", ".htm")):
        title, text = _html_text(data.decode("utf-8", "replace"))
        return Document(title or name, text, os.path.abspath(source), "html")
    return Document(name, data.decode("utf-8", "replace"), os.path.abspath(source), "text")


def _load_url(url, browser, timeout):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Language": "it,en;q=0.8",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            charset = resp.headers.get_content_charset() or "utf-8"
    except OSError as e:
        raise SourceError(f"impossibile scaricare {url}: {e}") from e

    if "pdf" in ctype or data[:5] == b"%PDF-":
        name = os.path.basename(urllib.parse.urlparse(url).path) or url
        return Document(name, _pdf_text(data), url, "pdf")

    title, text = _html_text(data.decode(charset, "replace"))
    kind = "web"
    if len(text) < MIN_PAGE_CHARS and browser:
        rendered = _render(url, timeout)
        if rendered:
            title2, text2 = _html_text(rendered)
            if len(text2) > len(text):
                title, text, kind = title2 or title, text2, "web (browser)"
    if not text.strip():
        raise SourceError(f"nessun testo estratto da {url}")
    return Document(title or url, text, url, kind)


def _html_text(html):
    import trafilatura

    text = trafilatura.extract(
        html, output_format="markdown", include_tables=True,
        include_links=False, include_comments=False, favor_recall=True) or ""
    meta = trafilatura.extract_metadata(html)
    return (meta.title if meta and meta.title else ""), text


def _render(url, timeout):
    """The page's HTML after JavaScript has run, or None without a browser."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(**_launch_options())
            page = b.new_page(user_agent=USER_AGENT, locale="it-IT")
            page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            html = page.content()
            b.close()
            return html
    except Error:
        return None


def _launch_options():
    # ANALIZZA_CHROMIUM: a Chromium binary to use instead of Playwright's own
    # (for tests on machines where the browser download is not possible).
    path = os.environ.get("ANALIZZA_CHROMIUM")
    return {"executable_path": path, "args": ["--no-sandbox"]} if path else {}


def _pdf_text(data):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, ValueError) as e:
        raise SourceError(f"PDF illeggibile: {e}") from e
    text = "\n\n".join(p.strip() for p in pages if p.strip())
    if len(text) < 100 * max(len(pages), 1) // 2:
        raise SourceError(
            "il PDF non contiene testo (probabilmente è una scansione): "
            "l'OCR non è supportato")
    return text
