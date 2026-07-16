"""Fonte condivisa: tabelle di sondaggi elettorali su Wikipedia.

Molti istituti italiani (SWG, Tecnè, Ipsos, EMG, Euromedia, Quorum,
Demopolis, Noto, YouTrend, ...) non pubblicano un archivio proprio
facilmente scrapabile: i dati compaiono in comunicati stampa, PDF o
articoli in prosa di terzi (vedi discussione in fase di design). La
pagina inglese "Opinion polling for the next Italian general election"
mantiene invece tabelle strutturate (wikitable) con firma
dell'istituto, data di rilevazione, campione e percentuali per
partito, aggiornate di continuo dalla community.

Questo modulo fa da parser comune: ogni crawler di istituto lo usa
filtrando le righe per nome dell'istituto (`Polling firm`), evitando
di duplicare 9 volte la stessa logica di parsing HTML/date.

Nota: le colonne partito cambiano nel tempo (nuove liste appaiono,
altre spariscono), quindi la mappatura è sempre fatta leggendo la riga
di intestazione della tabella corrente, mai hard-coded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

import requests
from bs4 import BeautifulSoup

from .base import RawPartyResult, RawPollRecord

WIKIPEDIA_URL = (
    "https://en.wikipedia.org/wiki/"
    "Opinion_polling_for_the_next_Italian_general_election"
)

# Colonne di metadato riga, non partiti.
_COLONNE_NON_PARTITO = {"fieldwork date", "polling firm", "sample size", "others", "lead", "ref", "ref."}

# Valori cella che indicano dato mancante (non uno zero reale).
_VALORI_MANCANTI = {"", "-", "–", "—", "n/a", "did not exist", "tbd"}

_MESI = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _pulisci_testo(cell) -> str:
    return cell.get_text(" ", strip=True)


def _numero(testo: str) -> float | None:
    testo = testo.strip().lower()
    if testo in _VALORI_MANCANTI:
        return None
    testo = testo.replace(",", "").replace("%", "")
    try:
        return float(testo)
    except ValueError:
        return None


def _campione(testo: str) -> int | None:
    n = _numero(testo)
    return int(n) if n is not None else None


def _parse_fieldwork_date(testo: str, anno: int) -> date | None:
    """Converte intervalli tipo '18-23 Feb', '9 June', '2-3 Apr' nell'ULTIMO
    giorno dell'intervallo: è la data salvata in polls.data_rilevazione,
    coerente con la definizione "ultimo giorno di raccolta dati"."""
    testo = testo.replace("–", "-").replace("—", "-").strip()
    if not testo:
        return None
    parti = testo.split("-")
    ultima = parti[-1].strip()
    token = ultima.split()
    if len(token) == 2:
        giorno_str, mese_str = token
    elif len(token) == 1 and len(parti) > 1:
        giorno_str = token[0]
        primo_token = parti[0].strip().split()
        mese_str = primo_token[-1] if primo_token else ""
    else:
        return None
    mese = _MESI.get(mese_str.strip().lower()[:3])
    if mese is None:
        return None
    cifre = re.sub(r"\D", "", giorno_str)
    if not cifre:
        return None
    try:
        return date(anno, mese, int(cifre))
    except ValueError:
        return None


@dataclass
class _TabellaSondaggi:
    intestazioni: list[str]
    righe: list[list[str]]
    anno: int


def _trova_anno_precedente(tag, anno_default: int | None = None) -> int:
    """Risale ai tag precedenti nel DOM cercando l'intestazione di sezione
    con l'anno a 4 cifre sotto cui ricade la tabella corrente.

    Alcune pagine Wikipedia (es. quelle dedicate a UNA singola elezione
    passata, come "Opinion polling for the 2022 Italian general
    election") non ripetono mai l'anno negli heading, a differenza della
    pagina "per la prossima elezione" che ne ha bisogno per distinguere
    più cicli elettorali. In quel caso, senza `anno_default` esplicito
    il fallback sarebbe l'anno corrente — sbagliato per dati storici.
    """
    corrente = tag.find_previous(["h2", "h3", "h4"])
    while corrente is not None:
        m = re.search(r"(20\d{2})", corrente.get_text(strip=True))
        if m:
            return int(m.group(1))
        corrente = corrente.find_previous(["h2", "h3", "h4"])
    return anno_default if anno_default is not None else date.today().year


def _estrai_tabelle(html: str, anno_default: int | None = None) -> list[_TabellaSondaggi]:
    soup = BeautifulSoup(html, "html.parser")
    tabelle = []
    for tabella_html in soup.select("table.wikitable"):
        righe_html = tabella_html.find_all("tr")
        if not righe_html:
            continue
        intestazioni = [_pulisci_testo(c) for c in righe_html[0].find_all(["th", "td"])]
        if not any(h.lower() == "polling firm" for h in intestazioni):
            continue  # non è una tabella di sondaggi per istituto
        righe = []
        for tr in righe_html[1:]:
            celle = tr.find_all(["td", "th"])
            if celle:
                righe.append([_pulisci_testo(c) for c in celle])
        tabelle.append(
            _TabellaSondaggi(intestazioni, righe, _trova_anno_precedente(tabella_html, anno_default))
        )
    return tabelle


def fetch_html() -> str:
    resp = requests.get(
        WIKIPEDIA_URL,
        headers={"User-Agent": "PollHubItalia/0.1 (+https://github.com/pollhub)"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.text


def estrai_sondaggi_istituto(
    html: str,
    pollster_slug: str,
    nomi_istituto: list[str],
    anno_default: int | None = None,
) -> list[RawPollRecord]:
    """Estrae i sondaggi di un istituto specifico da tutte le tabelle
    della pagina. `nomi_istituto` è la lista di varianti testuali con cui
    Wikipedia riporta il nome (case-insensitive, match anche parziale:
    es. 'EMG' matcha anche 'EMG Different').

    `anno_default` va passato esplicitamente quando si usa una pagina
    diversa da quella "per la prossima elezione" (es. una pagina storica
    dedicata a una singola elezione passata, che non ripete l'anno negli
    heading): senza, `_trova_anno_precedente` cadrebbe sul fallback
    "anno corrente", etichettando erroneamente sondaggi vecchi con
    l'anno di oggi."""
    nomi_lower = [n.lower() for n in nomi_istituto]
    record: list[RawPollRecord] = []

    for tabella in _estrai_tabelle(html, anno_default):
        intestazioni = tabella.intestazioni
        try:
            idx_data = next(i for i, h in enumerate(intestazioni) if h.lower() == "fieldwork date")
            idx_istituto = next(i for i, h in enumerate(intestazioni) if h.lower() == "polling firm")
        except StopIteration:
            continue
        idx_campione = next(
            (i for i, h in enumerate(intestazioni) if h.lower() == "sample size"), None
        )
        colonne_partito = [
            (i, h) for i, h in enumerate(intestazioni)
            if h.lower() not in _COLONNE_NON_PARTITO and i not in (idx_data, idx_istituto, idx_campione)
        ]

        for riga in tabella.righe:
            if idx_istituto >= len(riga):
                continue
            nome_istituto_riga = riga[idx_istituto]
            if not any(n in nome_istituto_riga.lower() for n in nomi_lower):
                continue

            data_rilevazione = _parse_fieldwork_date(
                riga[idx_data] if idx_data < len(riga) else "", tabella.anno
            )
            if data_rilevazione is None:
                continue

            campione = (
                _campione(riga[idx_campione])
                if idx_campione is not None and idx_campione < len(riga)
                else None
            )

            risultati = []
            for i, nome_colonna in colonne_partito:
                if i >= len(riga):
                    continue
                valore = _numero(riga[i])
                if valore is not None:
                    risultati.append(RawPartyResult(nome_partito_raw=nome_colonna, percentuale=valore))

            if not risultati:
                continue

            record.append(
                RawPollRecord(
                    pollster_slug=pollster_slug,
                    data_rilevazione=data_rilevazione,
                    data_pubblicazione=data_rilevazione,
                    committente=None,
                    campione=campione,
                    metodo=None,
                    fonte="Wikipedia: Opinion polling for the next Italian general election",
                    url=WIKIPEDIA_URL,
                    risultati=risultati,
                    raw_payload={
                        "intestazioni": intestazioni,
                        "riga": riga,
                        "anno_tabella": tabella.anno,
                    },
                )
            )
    return record
