# analizza

Phase 2 of [plan.md](plan.md): read a contract, terms of service or privacy policy with the local model and list the clauses that matter, each with a quote checked against the document.

```bash
analizza https://example.com/terms
analizza ~/Downloads/contratto.pdf
analizza condizioni.txt --model qwen3.5-9b
```

It starts llama-swap if needed, prints its progress, and writes two files in the current directory:

- `<title>-<date>.md`: the report, in Italian, also for documents in English (the quotes stay in the original language);
- `<title>-<date>.testo.md`: the text that was extracted and analysed, to look up the quotes and to check that nothing was lost (a page that needs a login, a cookie wall...).

Options: `--out FILE` for the report's path, `--model ID` for another model of llama-swap (`ai models` lists them), `--no-browser` to never use the headless browser, `--max-chars N` for the size of each part (see below). `analizza --help` shows them all.

## How it works

1. **Reading.** A URL is downloaded and its main text extracted with [trafilatura](https://github.com/adbar/trafilatura) (menus, banners and footers dropped). If the page has almost no text (under 2000 characters), it is probably built by JavaScript: it is opened again in headless Chromium ([Playwright](https://playwright.dev/python/)) and extracted from there. PDFs are read with [pypdf](https://github.com/py-pdf/pypdf); a PDF without text (a scan) is refused, since there is no OCR. Other files are read as text.
2. **Parts.** The text is split into parts of at most 10,000 characters (about 3,000 tokens), at headings (`Art. 3`, `Articolo 3`, `## ...`, `3. Durata`) where possible. A small model reads a few pages carefully but loses clauses in a long text: several short parts give better results than one long one.
3. **Clauses.** Each part is sent to the model with a fixed checklist: duration and renewal, prices and penalties, suspension, unilateral changes, personal data, rights on the customer's content, liability, disputes, withdrawal, other unusual terms. The model answers with a JSON list: category, severity (alta/media/bassa), risk in Italian, and the clause **copied word for word**. Thinking is off: it makes the models slow without better quotes. An answer that is not JSON is asked again once.
4. **Quote check.** Every quote is looked up in the document:
   - **verified**: in the text word for word (spacing, quote marks and emphasis aside);
   - **almost exact**: at least 90% similar to a passage: the model changed a word or two; the report shows the **original passage** instead of the model's version;
   - **not found**: nowhere in the text; listed apart as not reliable.
   The same clause found twice (e.g. at the border of two parts) is reported once.
5. **Report**: summary by category and severity, clauses by category with their quotes, categories with nothing found (to check by hand), unreliable quotes, parts the model could not answer.

## Reading the report

- A clause with a verified quote is really in the document: what remains to judge is the model's explanation of the risk.
- An empty category does not mean the document has no such clause: the model can miss one. For a contract that matters, read at least the categories marked "senza clausole segnalate".
- Not a legal opinion: the report says where to look and why.

## Time

With Gemma 4 26B-A4B a part takes about 30–60 s (reading at ~250 tokens/s, answering at ~21 tokens/s): a 10-page document is analysed in 3–6 minutes. With `--model qwen3.5-9b` it is about twice as fast, with less reliable explanations (docs/benchmark.md).

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests use a fake llama-swap; without the extraction libraries (outside the playbook's virtual environment) the web, PDF and browser tests are skipped. With them:

```bash
~/.local/opt/analizza/venv/bin/python -m unittest discover -s tests
```
