# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the model's quotes against the document.

This is what makes a small local model usable on contracts: it can still miss
a clause, but a quote it made up, or changed, is caught and shown as such.

  verified   the quote is in the text, word for word (spacing, quote marks
             and markdown emphasis aside)
  close      at least 90% similar to a passage of the text: the model changed
             a word or two; the report shows the original passage
  missing    nowhere in the text: not reliable
"""

import difflib
import re
import unicodedata

CLOSE_RATIO = 0.9
MIN_QUOTE = 12


def normalize(text):
    text = unicodedata.normalize("NFKC", text)
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'),
                 ("«", '"'), ("»", '"'), ("*", ""), ("_", "")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip().lower()


class Checker:
    def __init__(self, text):
        self.norm = normalize(text)
        # Passages to compare a non-exact quote with: sentences and lines,
        # alone and two by two (a quote often spans two sentences).
        units = []
        for line in text.splitlines():
            units += [s for s in re.split(r"(?<=[.;:])\s+", line.strip()) if s]
        units = [u for u in units if len(u) >= MIN_QUOTE]
        self.passages = [(normalize(u), u) for u in units]
        self.passages += [(normalize(a + " " + b), a + " " + b) for a, b in zip(units, units[1:])]

    def check(self, quote):
        """("verified" | "close" | "missing", original passage or None)."""
        q = normalize(quote).strip(" \"'.,;")
        if len(q) < MIN_QUOTE:
            return "missing", None
        if q in self.norm:
            return "verified", None
        best, best_ratio = None, 0.0
        for norm, orig in self.passages:
            # Cheap filters first: length, then difflib's upper bounds.
            if not 0.7 * len(q) <= len(norm) <= 1.4 * len(q):
                continue
            m = difflib.SequenceMatcher(None, q, norm, autojunk=False)
            if m.real_quick_ratio() < CLOSE_RATIO or m.quick_ratio() < CLOSE_RATIO:
                continue
            r = m.ratio()
            if r > best_ratio:
                best, best_ratio = orig, r
        if best_ratio >= CLOSE_RATIO:
            return "close", best
        return "missing", None
