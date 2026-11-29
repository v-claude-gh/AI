# SPDX-License-Identifier: GPL-3.0-or-later
"""analizza: read a contract or terms of service with the local model.

  analizza https://example.com/terms
  analizza contratto.pdf
  analizza condizioni.txt --model qwen3.5-9b

Writes a report in Italian (Markdown) with the unfavourable clauses, each
with its quote checked against the document, and the extracted text next to
it so every quote can be looked up.
"""

import argparse
import datetime
import os
import re
import sys
import time

from . import quotes, report, sections, sources
from .model import Client, ModelError


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "documento"


def dedupe(findings):
    """Keep one finding per clause: same category and overlapping quote."""
    kept = []
    for f in findings:
        key = quotes.normalize(f["original"] or f["citazione"])
        dup = next((k for k in kept if k["categoria"] == f["categoria"] and (
            key in quotes.normalize(k["original"] or k["citazione"])
            or quotes.normalize(k["original"] or k["citazione"]) in key)), None)
        if dup is None:
            kept.append(f)
        elif len(key) > len(quotes.normalize(dup["original"] or dup["citazione"])):
            kept[kept.index(dup)] = f
    return kept


def analyse(doc, client, max_chars):
    parts = sections.split(doc.text, max_chars)
    checker = quotes.Checker(doc.text)
    findings, failed = [], []
    for part in parts:
        label = f"parte {part.index} di {part.total}" + (f", {part.heading}" if part.heading else "")
        log(f"{time.strftime('%H:%M:%S')} {label} ({len(part.text)} caratteri)")
        items, _ = client.clauses(part.text, label)
        if items is None:
            failed.append(part.index)
            continue
        for item in items:
            status, original = checker.check(item["citazione"])
            findings.append({**item, "status": status, "original": original, "part": part.index})
    return dedupe(findings), len(parts), failed


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="analizza", description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 1)[1])
    parser.add_argument("source", help="URL, PDF, pagina HTML o file di testo")
    parser.add_argument("--model", default=os.environ.get("ANALIZZA_MODEL", "gemma-4-26b-a4b"),
                        help="modello di llama-swap (predefinito: %(default)s)")
    parser.add_argument("--url", default=os.environ.get("ANALIZZA_URL", "http://127.0.0.1:8080"),
                        help="indirizzo di llama-swap (predefinito: %(default)s)")
    parser.add_argument("--out", help="file del report (predefinito: <titolo>-<data>.md nella cartella corrente)")
    parser.add_argument("--no-browser", action="store_true",
                        help="non usare il browser headless per le pagine che richiedono JavaScript")
    parser.add_argument("--max-chars", type=int, default=10000,
                        help="caratteri per parte inviata al modello (predefinito: %(default)s)")
    args = parser.parse_args(argv)

    try:
        log(f"Lettura di {args.source}")
        doc = sources.load(args.source, browser=not args.no_browser)
        log(f"{doc.title}: {len(doc.text)} caratteri ({doc.kind})")
        client = Client(args.url, args.model)
        findings, n_parts, failed = analyse(doc, client, args.max_chars)
    except (sources.SourceError, ModelError) as e:
        sys.exit(f"analizza: {e}")

    now = datetime.datetime.now()
    out = args.out or f"{slug(doc.title)}-{now:%Y%m%d-%H%M}.md"
    text_file = re.sub(r"\.md$", "", out) + ".testo.md"
    with open(text_file, "w", encoding="utf-8") as f:
        f.write(f"<!-- Testo estratto da {doc.origin} -->\n\n{doc.text}\n")
    info = {"date": f"{now:%Y-%m-%d %H:%M}", "model": args.model, "parts": n_parts,
            "failed_parts": failed, "text_file": os.path.basename(text_file)}
    with open(out, "w", encoding="utf-8") as f:
        f.write(report.render(doc, findings, info))
    n_ok = sum(1 for f in findings if f["status"] != "missing")
    log(f"\n{n_ok} clausole segnalate, {len(findings) - n_ok} citazioni non trovate nel testo")
    print(os.path.abspath(out))
    return 0
