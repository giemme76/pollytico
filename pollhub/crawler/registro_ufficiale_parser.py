"""Parser a regole del PDF di un sondaggio del registro ufficiale
(sondaggipoliticoelettorali.it), senza LLM.

Funzione pura: riceve il testo estratto dal PDF (es. con pypdf) e
restituisce i risultati per partito più un esito di qualità. Non fa
rete né accede al database.

Struttura osservata nei PDF: metadati, poi uno o più blocchi

    Domanda:
    INTENZIONI DI VOTO

    Risposta:
    FRATELLI D'ITALIA-GIORGIA MELONI 27,8
    ...

Ogni istituto scrive le righe a modo suo: ordine qualsiasi (anche
crescente), valori con virgola decimale, a volte "%" o una variazione tra
parentesi ("7,5 (+0,5)"), righe di coalizione da escludere ("Coalizione
Centrosinistra 44,9"), voci "indecisi/astensione/non si esprime" e
"Totale" che non sono liste. Un sondaggio è "ok" solo se supera i
controlli di qualità, altrimenti "da_controllare" con il motivo:
meglio fermarsi che far entrare nella media un valore dubbio.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .base import RawPartyResult

# Sigle dei partiti come nel database (parties.sigla), con i pattern che
# li riconoscono nelle etichette libere degli istituti. L'ordine conta:
# il primo che corrisponde vince (AVS prima di +EU perché l'etichetta
# "ALLEANZA VERDI E SINISTRA-EUROPA VERDE..." contiene "europa").
_PATTERN_PARTITI: list[tuple[str, re.Pattern[str]]] = [
    ("FDI", re.compile(r"fratelli d.?italia|\bfdi\b|\bfratelli\b")),
    ("PD", re.compile(r"partito democratico|\bp\.? ?democratico|\bpd\b")),
    ("M5S", re.compile(r"movimento 5 stelle|mov\.? ?5 ?stelle|\bm5s\b|\b5 stelle\b")),
    ("FI", re.compile(r"forza italia")),
    ("AVS", re.compile(r"verdi.*sinistra|alleanza verdi|\bavs\b")),
    ("LEGA", re.compile(r"\blega\b")),
    ("FN", re.compile(r"futuro nazionale")),
    ("NM", re.compile(r"noi moderati")),
    ("SCN", re.compile(r"sud chiama nord")),
    ("+EU", re.compile(r"\+ ?europa|piu.? europa")),
    ("IV", re.compile(r"italia viva|casa riformista|\bc\.? ?rif\b")),
    ("AZIONE", re.compile(r"\bazione\b")),
]

PARTITI_PRINCIPALI = ("FDI", "PD", "M5S", "FI", "LEGA")

SOMMA_MIN = 95.0
SOMMA_MAX = 105.0

_RE_PAGINA = re.compile(r"Pagina\s+\d+\s+di\s*\n?\s*\d+", re.IGNORECASE)
_RE_INTESTAZIONE_DOMANDA = re.compile(r"^\s*Domanda:\s*$", re.IGNORECASE)
_RE_INTESTAZIONE_RISPOSTA = re.compile(r"^\s*Risposta:\s*$", re.IGNORECASE)
_RE_DOMANDA_VOTO = re.compile(
    r"intenzion\w* di voto|se si votasse|prossime elezioni|voterebbe|per quale (partito|lista)|stima.*voto",
    re.IGNORECASE,
)

_NUM = r"\d{1,3}(?:[.,]\d+)?"
# "etichetta 27,8" | "etichetta 28 %" | "etichetta 7,5 (+0,5)"
_RE_RIGA_VALORE = re.compile(rf"^(?P<etichetta>.*?\S)\s+(?P<valore>{_NUM})\s*%?\s*(?:\([^)]*\))?\s*$")
_RE_SOLO_NUMERO = re.compile(rf"^\s*(?P<valore>{_NUM})\s*%?\s*(?:\([^)]*\))?\s*$")

_RE_COALIZIONE = re.compile(
    r"^\s*(coalizione\b|centro ?destra\b|centro ?sinistra\b|campo largo\b|totale\b)|"
    r"\b(centro ?destra|centro ?sinistra)\s*(totale)?\s*$",
    re.IGNORECASE,
)
_RE_NON_LISTA = re.compile(
    r"indecis|astension|non si esprime|non sa\b|non risponde|non vot|bianch|nulle|"
    r"totale|stima %|su totale|dichiarazioni valide",
    re.IGNORECASE,
)
_RE_ALTRI = re.compile(r"^\s*(altri|altre|altro)\b", re.IGNORECASE)


@dataclass
class RigaRisposta:
    etichetta: str
    valore: float
    tipo: str  # "partito" | "altri" | "coalizione" | "non_lista" | "minore"
    sigla: str | None = None


@dataclass
class EsitoParsing:
    stato: str  # "ok" | "da_controllare" | "non_intenzioni_di_voto"
    motivo: str
    risultati: list[RawPartyResult] = field(default_factory=list)
    righe: list[RigaRisposta] = field(default_factory=list)
    domanda: str | None = None
    somma_liste: float | None = None


def _senza_accenti(testo: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c))


def _normalizza_etichetta(etichetta: str) -> str:
    t = _senza_accenti(etichetta).lower().replace("’", "'").replace("–", "-")
    return re.sub(r"\s+", " ", t).strip()


def _numero(testo: str) -> float:
    return float(testo.replace(",", "."))


def _classifica(etichetta: str) -> tuple[str, str | None]:
    norm = _normalizza_etichetta(etichetta)
    if _RE_NON_LISTA.search(norm):
        return "non_lista", None
    if _RE_COALIZIONE.search(norm):
        return "coalizione", None
    for sigla, pattern in _PATTERN_PARTITI:
        if pattern.search(norm):
            return "partito", sigla
    if _RE_ALTRI.search(norm):
        return "altri", None
    return "minore", None


def estrai_blocchi(testo_pdf: str) -> list[tuple[str, str]]:
    """Coppie (domanda, risposta) del PDF, ignorando i piè di pagina
    ("Pagina 2 di 3", dove il "3" finisce su una riga a parte)."""
    testo = _RE_PAGINA.sub("", testo_pdf)
    blocchi: list[tuple[str, str]] = []
    domanda: list[str] = []
    risposta: list[str] = []
    sezione = None
    for riga in testo.splitlines():
        if _RE_INTESTAZIONE_DOMANDA.match(riga):
            if sezione == "risposta":
                blocchi.append((" ".join(domanda).strip(), "\n".join(risposta).strip()))
            domanda, risposta, sezione = [], [], "domanda"
        elif _RE_INTESTAZIONE_RISPOSTA.match(riga):
            sezione = "risposta"
        elif sezione == "domanda":
            domanda.append(riga.strip())
        elif sezione == "risposta":
            risposta.append(riga)
    if sezione == "risposta":
        blocchi.append((" ".join(domanda).strip(), "\n".join(risposta).strip()))
    return blocchi


def trova_blocco_intenzioni(blocchi: list[tuple[str, str]]) -> tuple[str, str] | None:
    """Primo blocco la cui domanda riguarda l'intenzione di voto."""
    for domanda, risposta in blocchi:
        if _RE_DOMANDA_VOTO.search(domanda):
            return domanda, risposta
    return None


def _e_incompleta(riga: str) -> bool:
    """Una riga senza numero che finisce con un trattino o un connettivo
    prosegue sulla successiva."""
    fine = riga.rstrip().lower()
    return fine.endswith(("-", "–", ",")) or fine.endswith((" e", " di", " con", " per", " &"))


def parse_risposta(testo: str) -> tuple[list[RigaRisposta], list[str]]:
    """Righe 'etichetta valore'. Gestisce etichette spezzate su più
    righe e tabelle estratte con etichetta e valore su righe separate.
    Restituisce (righe lette, testi non assegnati a nessun valore)."""
    righe: list[RigaRisposta] = []
    scartati: list[str] = []
    in_attesa: list[str] = []

    def chiudi(etichetta: str, valore: float) -> None:
        tipo, sigla = _classifica(etichetta)
        righe.append(RigaRisposta(etichetta=etichetta, valore=valore, tipo=tipo, sigla=sigla))

    for riga in testo.splitlines():
        riga = riga.strip()
        if not riga:
            continue
        solo = _RE_SOLO_NUMERO.match(riga)
        if solo and in_attesa:
            # L'etichetta e' l'ultima riga in attesa, piu' eventuali righe
            # precedenti che ne sono evidentemente l'inizio ("...VERDE-").
            inizio = len(in_attesa) - 1
            while inizio > 0 and _e_incompleta(in_attesa[inizio - 1]):
                inizio -= 1
            if inizio > 0:
                scartati.append(" ".join(in_attesa[:inizio]))
            chiudi(" ".join(in_attesa[inizio:]), _numero(solo.group("valore")))
            in_attesa = []
            continue
        m = _RE_RIGA_VALORE.match(riga)
        if m:
            # Il testo in attesa si unisce all'etichetta solo se e' evidentemente
            # una continuazione ("...VERDE-" / "... E" a fine riga). Altrimenti
            # (es. "(stima % su dichiarazioni valide)") e' un'intestazione, che
            # non deve contaminare l'etichetta della riga successiva.
            if in_attesa and _e_incompleta(in_attesa[-1]):
                etichetta = " ".join(in_attesa + [m.group("etichetta")])
            else:
                if in_attesa:
                    scartati.append(" ".join(in_attesa))
                etichetta = m.group("etichetta")
            in_attesa = []
            chiudi(etichetta, _numero(m.group("valore")))
            continue
        in_attesa.append(riga)
        if len(in_attesa) > 3:  # testo lungo non seguito da numeri: non e' un'etichetta
            scartati.append(" ".join(in_attesa))
            in_attesa = []
    if in_attesa:
        scartati.append(" ".join(in_attesa))
    return righe, scartati


def _controlla(righe: list[RigaRisposta], scartati: list[str]) -> tuple[str, float | None]:
    """Ritorna (motivo di scarto o '', somma delle liste)."""
    liste = [r for r in righe if r.tipo in ("partito", "altri", "minore")]
    if not liste:
        return "nessuna lista letta", None
    somma = round(sum(r.valore for r in liste), 1)

    presenti = {r.sigla for r in righe if r.tipo == "partito"}
    mancanti = [s for s in PARTITI_PRINCIPALI if s not in presenti]
    if mancanti:
        return f"partiti principali mancanti: {', '.join(mancanti)}", somma

    doppi = [s for s in presenti if sum(1 for r in righe if r.sigla == s) > 1]
    if doppi:
        return f"partito letto piu' volte: {', '.join(sorted(doppi))}", somma

    if not SOMMA_MIN <= somma <= SOMMA_MAX:
        return f"somma delle liste {somma} fuori da {SOMMA_MIN:g}-{SOMMA_MAX:g}", somma

    illeggibili = [t for t in scartati if any(p.search(_normalizza_etichetta(t)) for _, p in _PATTERN_PARTITI)]
    if illeggibili:
        return f"riga con partito noto non letta: {illeggibili[0][:60]!r}", somma
    return "", somma


def analizza_pdf(testo_pdf: str) -> EsitoParsing:
    """Dal testo del PDF all'esito completo (vedi EsitoParsing.stato)."""
    blocco = trova_blocco_intenzioni(estrai_blocchi(testo_pdf))
    if blocco is None:
        return EsitoParsing(stato="non_intenzioni_di_voto", motivo="nessun blocco di intenzioni di voto")
    domanda, risposta = blocco
    righe, scartati = parse_risposta(risposta)
    motivo, somma = _controlla(righe, scartati)
    risultati = [RawPartyResult(nome_partito_raw=r.sigla, percentuale=r.valore) for r in righe if r.tipo == "partito"]
    if motivo:
        return EsitoParsing("da_controllare", motivo, risultati, righe, domanda, somma)
    return EsitoParsing("ok", "ok", risultati, righe, domanda, somma)
