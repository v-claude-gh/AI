# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of analizza: python3 -m unittest discover -s tests

The end-to-end tests run a fake llama-swap that answers like a model: it
returns, as quotes, the lines of the part it receives that contain known
words, plus one slightly changed quote and one invented. Tests that need the
extraction libraries are skipped when they are not installed; the browser
test runs only with ANALIZZA_CHROMIUM pointing to a Chromium binary.
"""

import http.server
import json
import os
import re
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from analizza import cli, model, quotes, sections, sources  # noqa: E402

CONTRACT = os.path.join(ROOT, "bench", "contract-it.md")
EXPECTED = os.path.join(ROOT, "bench", "expected.json")

try:
    import trafilatura  # noqa: F401
    import pypdf  # noqa: F401
    HAVE_LIBS = True
except ImportError:
    HAVE_LIBS = False


def contract_text():
    with open(CONTRACT, encoding="utf-8") as f:
        return f.read()


class QuoteTests(unittest.TestCase):
    def setUp(self):
        self.checker = quotes.Checker(contract_text())

    def test_exact_with_different_spacing_and_quotes(self):
        status, _ = self.checker.check(
            "Il Fornitore può  modificare in qualsiasi momento le presenti Condizioni")
        self.assertEqual(status, "verified")

    def test_close_quote_returns_original(self):
        status, original = self.checker.check(
            "Il Fornitore non è responsabile della perdita, del danneggiamento o "
            "dell'indisponibilità dei file del Cliente, qualunque ne sia la causa.")
        self.assertEqual(status, "close")
        self.assertIn("della indisponibilità", original)

    def test_quote_across_two_sentences(self):
        status, _ = self.checker.check(
            "Il Fornitore può modificare in qualsiasi momento le presenti Condizioni e "
            "le caratteristiche del Servizio, dandone comunicazione al Cliente tramite "
            "posta elettronica con un preavviso di quindici giorni 6.2 L'utilizzo del "
            "Servizio dopo la data di efficacia delle modifiche costituisce accettazione")
        self.assertIn(status, ("verified", "close"))

    def test_invented_quote(self):
        status, _ = self.checker.check("Il Cliente cede al Fornitore la proprietà dei suoi dispositivi.")
        self.assertEqual(status, "missing")

    def test_too_short(self):
        self.assertEqual(self.checker.check("penale")[0], "missing")


class SectionTests(unittest.TestCase):
    def test_parts_cover_the_text_and_respect_the_limit(self):
        text = contract_text()
        parts = sections.split(text, max_chars=1500)
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(p.text) <= 1500 for p in parts))
        joined = quotes.normalize(" ".join(p.text for p in parts))
        for par in sections.paragraphs(text):
            self.assertIn(quotes.normalize(par), joined)

    def test_parts_start_at_headings(self):
        parts = sections.split(contract_text(), max_chars=1500)
        self.assertTrue(all(p.heading for p in parts[1:]))
        self.assertTrue(any(p.text.startswith("## Art.") for p in parts[1:]))

    def test_long_paragraph_is_cut_at_sentences(self):
        par = " ".join(f"Frase numero {i} del paragrafo." for i in range(400))
        parts = sections.split(par, max_chars=1000)
        self.assertTrue(all(len(p.text) <= 1000 for p in parts))
        self.assertTrue(all(p.text.endswith(".") for p in parts))


class ParseTests(unittest.TestCase):
    def test_fences_prose_and_unknown_values(self):
        answer = ('Ecco:\n```json\n[{"categoria": "durata", "gravità": "alta", '
                  '"rischio": "r", "citazione": "c"}, {"categoria": "boh", '
                  '"gravita": "enorme", "rischio": "r2", "citazione": "c2"}, 3]\n```')
        items = model.parse_items(answer)
        self.assertEqual(items[0]["gravita"], "alta")
        self.assertEqual(items[1]["categoria"], "altro")
        self.assertEqual(items[1]["gravita"], "media")
        self.assertEqual(len(items), 2)

    def test_not_json(self):
        self.assertIsNone(model.parse_items("Non ci sono clausole."))
        self.assertEqual(model.parse_items("[]"), [])


# --- fake llama-swap ---------------------------------------------------------

KEYWORDS = {
    "rinnova tacitamente": "durata", "penale": "prezzi", "ISTAT": "prezzi",
    "perpetua": "contenuti", "partner": "dati", "Lugano": "controversie",
    "non è responsabile": "responsabilita",
}


class FakeModel(http.server.BaseHTTPRequestHandler):
    calls = []
    garbage_once = False

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = body["messages"][0]["content"]
        FakeModel.calls.append(body)
        text = prompt.split("TESTO:", 1)[1]
        items = []
        for line in text.splitlines():
            for word, cat in KEYWORDS.items():
                if word in line:
                    quote = re.sub(r"^\d+\.\d+\s+", "", line.strip())
                    if word == "non è responsabile":
                        quote = quote.replace("della indisponibilità", "dell'indisponibilità")
                    items.append({"categoria": cat, "gravita": "alta",
                                  "rischio": f"rischio {word}", "citazione": quote})
        if "Lugano" in text:
            items.append({"categoria": "controversie", "gravita": "media",
                          "rischio": "inventata", "citazione": "Il foro competente è quello di Zurigo."})
        content = json.dumps(items, ensure_ascii=False)
        if FakeModel.garbage_once:
            FakeModel.garbage_once = False
            content = "Ecco le clausole che ho trovato, spero sia utile."
        out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        path = os.path.join(self.server.static_dir, self.path.lstrip("/"))
        if not os.path.isfile(path):
            self.send_response(404)
            self.end_headers()
            return
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        ctype = "application/pdf" if path.endswith(".pdf") else "text/html; charset=utf-8"
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
        cls.server.static_dir = cls.tmp.name
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.tmp.cleanup()

    def run_cli(self, source, *extra):
        out = os.path.join(self.tmp.name, "report.md")
        FakeModel.calls = []
        code = cli.main([source, "--url", self.url, "--out", out, "--max-chars", "2500", *extra])
        self.assertEqual(code, 0)
        with open(out, encoding="utf-8") as f:
            return f.read()

    def test_text_file(self):
        rep = self.run_cli(CONTRACT)
        self.assertGreater(len(FakeModel.calls), 1)          # split into parts
        self.assertTrue(all(c["chat_template_kwargs"] == {"enable_thinking": False}
                            for c in FakeModel.calls))
        self.assertIn("Citazione verificata nel testo", rep)
        self.assertIn("della indisponibilità", rep)            # original shown for the close quote
        self.assertIn("## Citazioni non trovate nel testo", rep)
        self.assertIn("Zurigo", rep.split("## Citazioni non trovate nel testo")[1])
        self.assertIn("Sospensione e interruzione", rep.split("## Categorie senza clausole segnalate")[1])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "report.testo.md")))
        self.assertEqual(rep.count("rischio rinnova tacitamente"), 1)

    def test_retry_on_prose_answer(self):
        FakeModel.garbage_once = True
        rep = self.run_cli(CONTRACT)
        self.assertNotIn("## Parti non analizzate", rep)

    @unittest.skipUnless(HAVE_LIBS, "trafilatura/pypdf not installed")
    def test_web_page(self):
        body = "".join(f"<p>{p}</p>" for p in sections.paragraphs(contract_text()))
        with open(os.path.join(self.tmp.name, "tos.html"), "w", encoding="utf-8") as f:
            f.write(f"<html><head><title>Condizioni NuvolaBox</title></head><body>"
                    f"<nav>Home | Prezzi | Accedi</nav><main>{body}</main>"
                    f"<footer>Cookie</footer></body></html>")
        rep = self.run_cli(self.url + "/tos.html", "--no-browser")
        self.assertIn("# Analisi: Condizioni NuvolaBox", rep)
        self.assertIn("Citazione verificata nel testo", rep)

    @unittest.skipUnless(HAVE_LIBS, "trafilatura/pypdf not installed")
    def test_pdf(self):
        lines = [line for line in contract_text().splitlines() if line.strip()][:40]
        path = os.path.join(self.tmp.name, "contratto.pdf")
        write_pdf(path, lines)
        doc = sources.load(path)
        self.assertEqual(doc.kind, "pdf")
        self.assertIn("rinnova tacitamente", doc.text)

    @unittest.skipUnless(HAVE_LIBS, "trafilatura/pypdf not installed")
    def test_pdf_without_text(self):
        path = os.path.join(self.tmp.name, "scansione.pdf")
        write_pdf(path, [])
        with self.assertRaises(sources.SourceError):
            sources.load(path)

    @unittest.skipUnless(HAVE_LIBS and os.environ.get("ANALIZZA_CHROMIUM"), "no Chromium")
    def test_page_built_by_javascript(self):
        text = json.dumps(contract_text())
        with open(os.path.join(self.tmp.name, "spa.html"), "w", encoding="utf-8") as f:
            f.write("<html><head><title>App</title></head><body><div id=app></div><script>"
                    f"const t = {text};"
                    "document.getElementById('app').innerHTML = t.split('\\n\\n')"
                    ".map(p => '<p>' + p + '</p>').join('');</script></body></html>")
        doc = sources.load(self.url + "/spa.html")
        self.assertEqual(doc.kind, "web (browser)")
        self.assertIn("rinnova tacitamente", doc.text)


def write_pdf(path, lines):
    """A minimal one-page PDF with the given lines of text (Helvetica, Latin-1)."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    ops = ["BT", "/F1 7 Tf", "9 TL", "30 820 Td"]
    for line in lines:
        ops.append(f"({esc(line[:150])}) Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    with open(path, "wb") as f:
        f.write(out)


if __name__ == "__main__":
    unittest.main()
