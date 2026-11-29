# SPDX-License-Identifier: GPL-3.0-or-later
"""The report, in Italian Markdown."""

from .model import CATEGORIES

SEVERITY_ORDER = {"alta": 0, "media": 1, "bassa": 2}
SEVERITY_LABEL = {"alta": "ALTA", "media": "media", "bassa": "bassa"}


def _quote_block(text):
    return "\n".join("> " + line for line in text.splitlines() or [""])


def render(doc, findings, info):
    """findings: dicts with categoria, gravita, rischio, citazione, status, original, part."""
    reliable = [f for f in findings if f["status"] != "missing"]
    unreliable = [f for f in findings if f["status"] == "missing"]
    out = [
        f"# Analisi: {doc.title}",
        "",
        f"- **Fonte**: {doc.origin} ({doc.kind})",
        f"- **Data**: {info['date']}",
        f"- **Modello**: {info['model']}",
        f"- **Testo**: {len(doc.text):_} caratteri, analizzato in {info['parts']} parti".replace("_", "."),
        f"- **Testo estratto**: `{info['text_file']}`",
        "",
        "> Analisi automatica fatta da un modello locale: non è una consulenza legale. "
        "Ogni citazione è confrontata con il testo del documento; una categoria senza "
        "clausole segnalate non vuol dire che il documento non ne contenga.",
        "",
        "## Riepilogo",
        "",
        "| Categoria | Alta | Media | Bassa |",
        "| --- | --- | --- | --- |",
    ]
    for cid, title, _ in CATEGORIES:
        fs = [f for f in reliable if f["categoria"] == cid]
        if fs:
            counts = [sum(1 for f in fs if f["gravita"] == s) for s in ("alta", "media", "bassa")]
            out.append(f"| {title} | {counts[0]} | {counts[1]} | {counts[2]} |")
    if not reliable:
        out.append("| nessuna clausola segnalata | | | |")
    verified = sum(1 for f in findings if f["status"] == "verified")
    close = sum(1 for f in findings if f["status"] == "close")
    out += [
        "",
        f"Citazioni: {verified} verificate parola per parola, {close} quasi esatte "
        f"(mostrato il testo originale), {len(unreliable)} non trovate nel documento.",
        "",
        "## Clausole",
        "",
    ]
    for cid, title, _ in CATEGORIES:
        fs = sorted((f for f in reliable if f["categoria"] == cid),
                    key=lambda f: SEVERITY_ORDER[f["gravita"]])
        if not fs:
            continue
        out += [f"### {title}", ""]
        for f in fs:
            out += [f"**[{SEVERITY_LABEL[f['gravita']]}]** {f['rischio']}", ""]
            if f["status"] == "verified":
                out += [_quote_block(f["citazione"]), "", "*Citazione verificata nel testo.*", ""]
            else:
                out += [_quote_block(f["original"]), "",
                        "*Testo originale: il modello lo aveva citato con piccole differenze "
                        f"(\"{f['citazione']}\").*", ""]
    empty = [title for cid, title, _ in CATEGORIES
             if cid != "altro" and not any(f["categoria"] == cid for f in reliable)]
    if empty:
        out += ["## Categorie senza clausole segnalate", "",
                "Da controllare comunque sul testo: " + ", ".join(empty) + ".", ""]
    if unreliable:
        out += ["## Citazioni non trovate nel testo", "",
                "Il modello le ha riportate ma non compaiono nel documento: possono essere "
                "riassunti o invenzioni. **Non considerarle affidabili** senza averle "
                "cercate nel testo.", ""]
        for f in unreliable:
            out += [f"- [{f['gravita']}] {f['rischio']} — \"{f['citazione']}\" (parte {f['part']})"]
        out.append("")
    if info.get("failed_parts"):
        out += ["## Parti non analizzate", "",
                "Il modello non ha restituito una risposta leggibile per le parti "
                + ", ".join(str(p) for p in info["failed_parts"])
                + ": rilancia l'analisi o leggile direttamente.", ""]
    return "\n".join(out)
