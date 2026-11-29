# SPDX-License-Identifier: GPL-3.0-or-later
"""Split a document into parts small enough for the model.

A small local model reads a few pages carefully but loses clauses in a long
text, so the document is cut into parts of at most max_chars, preferably at
headings (articles, numbered sections), never inside a paragraph unless the
paragraph alone is too long.
"""

import re
from dataclasses import dataclass

# Markdown headings, "Art. 3", "Articolo 3", "Section 3", "Sezione 3".
HEADING = re.compile(r"^(#{1,6}\s|art(icolo|\.)\s*\d|section\s+\d|sezione\s+\d)", re.I)
# "3. Durata" or "3) DURATA": a numbered line is a heading only when short and
# without a final period, otherwise it is a numbered clause ("3.2 Alla ...").
NUMBERED = re.compile(r"^\d{1,2}(\.\d{1,2})*[.)]?\s+\S")


@dataclass
class Part:
    index: int
    total: int
    heading: str
    text: str


def paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _is_heading(par):
    first = par.splitlines()[0].strip()
    if HEADING.match(first):
        return len(first) < 120
    return bool(NUMBERED.match(first)) and len(first) < 80 and not first.endswith((".", ";", ":"))


def _split_long(par, max_chars):
    """A paragraph longer than max_chars, cut at sentence ends."""
    out, cur = [], ""
    for sentence in re.split(r"(?<=[.;:!?])\s+", par):
        if cur and len(cur) + len(sentence) + 1 > max_chars:
            out.append(cur)
            cur = ""
        while len(sentence) > max_chars:
            out.append(sentence[:max_chars])
            sentence = sentence[max_chars:]
        cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    return out


def split(text, max_chars=10000):
    chunks, cur, heading, cur_heading = [], [], "", ""
    size = 0
    for par in paragraphs(text):
        if _is_heading(par):
            heading = par.splitlines()[0].lstrip("# ").strip()[:80]
            # Start a new part at a heading once the current one is half full.
            if cur and size > max_chars // 2:
                chunks.append((cur_heading, cur))
                cur, size = [], 0
        pieces = _split_long(par, max_chars) if len(par) > max_chars else [par]
        for piece in pieces:
            if cur and size + len(piece) + 2 > max_chars:
                chunks.append((cur_heading, cur))
                cur, size = [], 0
            if not cur:
                cur_heading = heading
            cur.append(piece)
            size += len(piece) + 2
    if cur:
        chunks.append((cur_heading, cur))
    return [Part(i + 1, len(chunks), h, "\n\n".join(c)) for i, (h, c) in enumerate(chunks)]
