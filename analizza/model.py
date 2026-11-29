# SPDX-License-Identifier: GPL-3.0-or-later
"""Ask the local model, through llama-swap, for the clauses of one part."""

import json
import re
import urllib.error
import urllib.request

# Fixed checklist: id, title in the report, what the model is told to look for.
CATEGORIES = [
    ("durata", "Durata, rinnovo e disdetta",
     "durata, rinnovo automatico o tacito, disdetta, termini di preavviso, modalità di comunicazione richieste"),
    ("prezzi", "Prezzi, aumenti e penali",
     "prezzi, aumenti automatici o unilaterali, costi nascosti o accessori, penali, interessi"),
    ("sospensione", "Sospensione e interruzione",
     "sospensione, interruzione o cessazione del servizio da parte del fornitore"),
    ("modifiche", "Modifiche unilaterali",
     "modifiche delle condizioni o del servizio decise dal fornitore, accettazione tacita"),
    ("dati", "Dati personali",
     "dati personali: cessione o comunicazione a terzi, profilazione, marketing, conservazione, trasferimento all'estero"),
    ("contenuti", "Diritti sui contenuti",
     "licenze o diritti del fornitore sui contenuti, file, opere o dati caricati dal cliente"),
    ("responsabilita", "Responsabilità e garanzie",
     "esclusioni o limitazioni di responsabilità, rinunce a garanzie, obblighi di manleva a carico del cliente"),
    ("controversie", "Controversie",
     "legge applicabile, foro competente, arbitrato, rinuncia ad azioni collettive o di classe"),
    ("recesso", "Recesso e rimborsi",
     "recesso del cliente, rimborsi, restituzioni, condizioni per uscire dal contratto"),
    ("altro", "Altro",
     "altre clausole insolite o gravose per il cliente"),
]
CATEGORY_IDS = [c[0] for c in CATEGORIES]
SEVERITIES = ("alta", "media", "bassa")


class ModelError(Exception):
    """The model or llama-swap failed; the message is for the user."""


def prompt(part_text, part_label):
    checklist = "\n".join(f"- {cid}: {desc}" for cid, _, desc in CATEGORIES)
    return f"""Sei un consulente che tutela il consumatore. Leggi la parte di contratto o di condizioni d'uso qui sotto ({part_label}) e individua le clausole sfavorevoli, rischiose o insolite per il cliente.

Categorie:
{checklist}

Rispondi SOLO con un array JSON, senza altro testo. Ogni elemento ha i campi:
- "categoria": uno degli identificativi qui sopra (es. "durata");
- "gravita": "alta", "media" o "bassa";
- "rischio": una o due frasi in italiano su cosa comporta per il cliente;
- "citazione": il testo della clausola copiato parola per parola dal documento, nella sua lingua originale, senza correggerlo né riassumerlo.

Se in questa parte non ci sono clausole rilevanti rispondi [].

TESTO:

{part_text}"""


def parse_items(answer):
    """The JSON array in the answer (code fences and prose tolerated), or None."""
    text = re.sub(r"```(?:json)?", "", answer)
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(value, list):
        return None
    items = []
    for v in value:
        if not isinstance(v, dict):
            continue
        cat = str(v.get("categoria", "")).strip().lower()
        sev = str(v.get("gravita", v.get("gravità", ""))).strip().lower()
        items.append({
            "categoria": cat if cat in CATEGORY_IDS else "altro",
            "gravita": sev if sev in SEVERITIES else "media",
            "rischio": str(v.get("rischio", "")).strip(),
            "citazione": str(v.get("citazione", "")).strip(),
        })
    return items


class Client:
    def __init__(self, url, model, timeout=1800):
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _post(self, path, body):
        req = urllib.request.Request(
            self.url + path, data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise ModelError(f"il modello {self.model} ha risposto HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, OSError) as e:
            raise ModelError(f"llama-swap non risponde su {self.url}: {e} (prova 'ai on')") from e

    def ask(self, text, max_tokens=3000):
        r = self._post("/v1/chat/completions", {
            "model": self.model,
            "messages": [{"role": "user", "content": text}],
            "max_tokens": max_tokens,
            "temperature": 0.1,
            # No reasoning: the task is reading, and thinking makes small
            # models slow without making the quotes better.
            "chat_template_kwargs": {"enable_thinking": False},
        })
        return r["choices"][0]["message"].get("content") or ""

    def clauses(self, part_text, part_label):
        answer = self.ask(prompt(part_text, part_label))
        items = parse_items(answer)
        if items is None:
            # One retry: small models sometimes add prose around the JSON.
            answer = self.ask(prompt(part_text, part_label)
                              + "\n\nATTENZIONE: rispondi esclusivamente con l'array JSON.")
            items = parse_items(answer)
        return items, answer
