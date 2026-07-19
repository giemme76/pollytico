"""Fonte: registro nazionale dei sondaggi politico-elettorali.

L'art. 8 della legge 28/2000 obbliga chi realizza sondaggi elettorali a
pubblicarli su un sito ufficiale a cura della Presidenza del Consiglio
(www.sondaggipoliticoelettorali.it). Quel sito, però, è di fatto
inutilizzabile in modo automatico: è un'applicazione ASP.NET legata a
sessione, che richiede di "cliccare" un sondaggio alla volta per
vederne il contenuto, e i risultati sono salvati come testo libero non
strutturato (ogni istituto li scrive a modo suo).

Ruggero Marino Lazzaroni ha già risolto questo problema: mantiene uno
scraper che simula un browser, passa il testo di ogni sondaggio a un
LLM per estrarne i dati in formato strutturato, e pubblica il risultato
(aggiornato ogni giorno via GitHub Actions) come CSV/JSONL su GitHub
con licenza CC BY 4.0. A differenza della pagina Wikipedia "per la
prossima elezione" (ferma a fine 2024) o della Supermedia YouTrend/AGI
(un solo aggregato settimanale), questa fonte copre TUTTI gli istituti
individualmente ed è aggiornata praticamente in tempo reale (l'ultima
riga osservata in fase di sviluppo era di due giorni prima).

Repo sorgente: https://github.com/ruggsea/llm_italian_poll_scraper
Licenza CC BY 4.0: uso libero, richiede solo la citazione della fonte
(vedi ATTRIBUZIONE sotto, riportata nel campo `fonte` di ogni Poll).

Questo modulo si occupa SOLO di scaricare e fare il parsing del CSV in
strutture dati pulite (nessun accesso al DB): la scrittura su DB, la
normalizzazione nome-partito -> sigla e la deduplica vivono in
pollhub/scheduler/jobs.py (stesso schema di responsabilità degli altri
crawler), perché quella logica richiede `_sondaggio_gia_presente` e
`carica_mappa_alias`, già definite lì — importarle da qui creerebbe un
import circolare (jobs.py importa il pacchetto pollhub.crawler).
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime

import requests

from .base import RawPartyResult

URL_CSV = "https://raw.githubusercontent.com/ruggsea/llm_italian_poll_scraper/main/italian_polls.csv"
URL_REPO = "https://github.com/ruggsea/llm_italian_poll_scraper"
ATTRIBUZIONE = (
    "Registro nazionale sondaggi (legge 28/2000); dati estratti da "
    "Ruggero Marino Lazzaroni (github.com/ruggsea/llm_italian_poll_scraper), CC BY 4.0"
)

_USER_AGENT = "PollHubItalia/0.1 (+https://github.com/pollhub)"

# Colonne del CSV che sono metadati di riga, non un partito: tutto il
# resto dell'intestazione viene trattato come possibile colonna-partito
# e passato a valle a normalizza_partito(), che scarta (loggando) quelle
# senza un alias noto — es. "Altri", o liste minori/storiche come
# "Sinistra Ecologia Libertà" non più presenti nel nostro dataset.
_COLONNE_METADATO = {
    "Row", "Data Inserimento", "Realizzatore", "Committente", "Titolo",
    "text", "domanda", "national_poll_rationale", "national_poll",
}

# Sotto questa soglia di partiti riconosciuti scartiamo la riga: stesso
# principio di sicurezza usato per la Supermedia (youtrend_supermedia.py)
# — un CSV alimentato da un LLM su testo libero può occasionalmente
# produrre righe vuote o sfasate (lo segnala lo stesso autore nel
# readme del repo), meglio perdere quella riga che importare dati
# palesemente incompleti.
SOGLIA_MINIMA_PARTITI = 4


@dataclass
class RigaRegistroNazionale:
    data: date
    realizzatore: str
    committente: str | None
    titolo: str | None
    domanda: str | None
    risultati: list[RawPartyResult]
    indecisi: float | None = None
    affluenza: float | None = None


# Indecisi/affluenza non sono colonne strutturate del CSV: quando
# presenti, compaiono solo nel campo di testo grezzo `text` (il
# comunicato originale dell'istituto, prima che l'LLM a monte lo
# strutturi in colonne-partito). Verificato SOLO per Demopolis, dove il
# formato è consistente ("Indecisi: NN%", "Affluenza: NN%") su tutti i
# comunicati osservati: per gli altri istituti il formato non è
# verificato (alcuni fondono indecisi e astenuti in un solo numero,
# altri non lo riportano affatto), quindi l'estrazione resta
# volutamente ristretta a Demopolis piuttosto che tentare un pattern
# generico che potrebbe leggere male un formato mai controllato.
_REALIZZATORI_CON_INDECISI_AFFLUENZA = ("demopolis",)

_RE_INDECISI = re.compile(r"indecisi\D{0,5}([\d.,]+)\s*%", re.IGNORECASE)
_RE_AFFLUENZA = re.compile(r"affluenza\D{0,5}([\d.,]+)\s*%", re.IGNORECASE)


def _estrai_indecisi_affluenza(realizzatore: str, testo: str) -> tuple[float | None, float | None]:
    if not any(nome in realizzatore.lower() for nome in _REALIZZATORI_CON_INDECISI_AFFLUENZA):
        return None, None
    m_indecisi = _RE_INDECISI.search(testo or "")
    m_affluenza = _RE_AFFLUENZA.search(testo or "")
    indecisi = _numero(m_indecisi.group(1)) if m_indecisi else None
    affluenza = _numero(m_affluenza.group(1)) if m_affluenza else None
    return indecisi, affluenza


def _parse_data_italiana(testo: str) -> date | None:
    testo = (testo or "").strip()
    try:
        return datetime.strptime(testo, "%d/%m/%Y").date()
    except ValueError:
        return None


def _numero(testo: str) -> float | None:
    testo = (testo or "").strip()
    if not testo:
        return None
    try:
        return float(testo.replace(",", "."))
    except ValueError:
        return None


def fetch_csv() -> str:
    resp = requests.get(URL_CSV, headers={"User-Agent": _USER_AGENT}, timeout=60)
    resp.raise_for_status()
    return resp.text


def estrai_sondaggi(testo_csv: str) -> list[RigaRegistroNazionale]:
    """Fa il parsing del CSV (con il modulo csv, non splittando a mano
    sulle righe: molti campi come "text" contengono newline dentro
    virgolette, spezzerebbero un parsing ingenuo riga-per-riga)."""
    lettore = csv.DictReader(io.StringIO(testo_csv))
    righe: list[RigaRegistroNazionale] = []

    for riga in lettore:
        # Il classificatore LLM a monte segna già se una riga è
        # davvero un sondaggio nazionale di intenzione di voto (a
        # differenza, es., di un sondaggio regionale o su un singolo
        # leader): ci fidiamo di questo filtro invece di reinventarlo.
        if (riga.get("national_poll") or "").strip() != "1":
            continue

        data = _parse_data_italiana(riga.get("Data Inserimento", ""))
        if data is None:
            continue

        realizzatore = (riga.get("Realizzatore") or "").strip()
        if not realizzatore:
            continue

        risultati: list[RawPartyResult] = []
        for colonna, valore in riga.items():
            if colonna in _COLONNE_METADATO:
                continue
            numero = _numero(valore)
            if numero is not None and numero > 0:
                risultati.append(RawPartyResult(nome_partito_raw=colonna, percentuale=numero))

        if len(risultati) < SOGLIA_MINIMA_PARTITI:
            continue

        indecisi, affluenza = _estrai_indecisi_affluenza(realizzatore, riga.get("text", ""))

        righe.append(
            RigaRegistroNazionale(
                data=data,
                realizzatore=realizzatore,
                committente=(riga.get("Committente") or "").strip() or None,
                titolo=(riga.get("Titolo") or "").strip() or None,
                domanda=(riga.get("domanda") or "").strip() or None,
                risultati=risultati,
                indecisi=indecisi,
                affluenza=affluenza,
            )
        )

    return righe
