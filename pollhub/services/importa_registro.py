"""Importazione dei sondaggi dal registro ufficiale (collector in proprio).

Entrano SOLO i sondaggi nazionali che superano tutti i controlli del
parser ("ok"); quelli "da controllare" per ora vengono ignorati. La data
usata è quella di inserimento nel registro, come nell'import dal mirror.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.orm import Session

from pollhub.crawler.registro_ufficiale_client import BASE_URL, RegistroError, e_nazionale, testo_da_pdf
from pollhub.crawler.registro_ufficiale_parser import PARTITI_PRINCIPALI, analizza_pdf
from pollhub.models.party import Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from pollhub.scheduler.jobs import (
    _SLUG_ISTITUTI_NOTI,
    _normalizza_nome_istituto,
    _ottieni_o_crea_pollster,
    _slug_da_nome_istituto,
    _sondaggio_gia_presente,
)

FONTE = "Registro nazionale dei sondaggi (L. 28/2000)"
INSERITO_DA = "registro_ufficiale"
GIORNI_DOPPIONE = 7  # stessi valori dello stesso istituto entro N giorni
GIORNI_MANUALE = 3  # un inserimento a mano cosi' vicino va guardato
INIZIO_RACCOLTA = date(2026, 11, 11)  # il mirror arrivava al 10/11/2026
GIORNI_FINESTRA = 14  # quanto indietro rileggere a ogni esecuzione


def data_di_partenza(oggi: date) -> date:
    return max(INIZIO_RACCOLTA, oggi - timedelta(days=GIORNI_FINESTRA))


@dataclass
class VoceImport:
    data: date
    realizzatore: str
    titolo: str | None
    esito: str  # importato | gia_presente | doppione | vicino_a_manuale | da_controllare | non_nazionale | non_intenzioni_di_voto | errore
    dettaglio: str = ""
    valori: dict[str, float] = field(default_factory=dict)


def _slug(realizzatore: str) -> str:
    """Slug che avrebbe l'istituto, senza crearlo (vedi _ottieni_o_crea_pollster)."""
    norm = _normalizza_nome_istituto(realizzatore)
    for noto in _SLUG_ISTITUTI_NOTI:
        if noto in norm:
            return noto
    return _slug_da_nome_istituto(realizzatore)


def _principali(valori: dict[str, float]) -> tuple:
    return tuple(round(valori[s], 2) if s in valori else None for s in PARTITI_PRINCIPALI)


def _confronta_con_esistenti(db, slug, giorno, committente, valori, visti) -> str | None:
    """Motivo per non inserire, o None. `visti` copre i sondaggi di questa
    esecuzione, cosi' la prova da' lo stesso esito della scrittura."""
    for s, g, c, v in visti:
        if s == slug and g == giorno and c == committente:
            return "gia_presente"
        if s == slug and abs((g - giorno).days) <= GIORNI_DOPPIONE and v == _principali(valori):
            return "doppione"
    pollster = db.query(Pollster).filter(Pollster.slug == slug).first()
    if pollster is None:
        return None
    if _sondaggio_gia_presente(db, pollster.id, giorno, committente):
        return "gia_presente"
    margine = timedelta(days=GIORNI_DOPPIONE)
    vicini = (
        db.query(Poll)
        .filter(Poll.pollster_id == pollster.id, Poll.stato == "attivo")
        .filter(Poll.data_rilevazione >= giorno - margine, Poll.data_rilevazione <= giorno + margine)
        .all()
    )
    for poll in vicini:
        righe = (
            db.query(Party.sigla, PollResult.percentuale)
            .join(PollResult, PollResult.party_id == Party.id)
            .filter(PollResult.poll_id == poll.id)
            .all()
        )
        if _principali({s: float(p) for s, p in righe}) == _principali(valori):
            return "doppione"
    for poll in vicini:
        if poll.inserito_da == "manuale" and abs((poll.data_rilevazione - giorno).days) <= GIORNI_MANUALE:
            return "vicino_a_manuale"
    return None


def importa_dal_registro(
    db: Session,
    client,
    *,
    dal: date,
    scrivi: bool = False,
    pagine_max: int = 30,
    leggi_testo=testo_da_pdf,
) -> list[VoceImport]:
    """Legge il registro dalla data `dal` e inserisce i soli "ok".
    Con `scrivi=False` non tocca il database."""
    partiti = {p.sigla: p for p in db.query(Party).all()}
    visti: list[tuple] = []
    voci: list[VoceImport] = []

    for riga, pagina in client.elenca(dal=dal, pagine_max=pagine_max):
        voce = VoceImport(riga.data_inserimento, riga.realizzatore, riga.titolo, "errore")
        voci.append(voce)
        try:
            det = client.dettaglio(riga, pagina)
            if not e_nazionale(det.meta.get("estensione")):
                voce.esito = "non_nazionale"
                continue
            if det.pdf is None:
                voce.dettaglio = "nessun PDF"
                continue
            analisi = analizza_pdf(leggi_testo(det.pdf))
        except RegistroError as exc:
            voce.dettaglio = str(exc)
            continue
        except Exception as exc:  # noqa: BLE001 - un PDF illeggibile non deve fermare gli altri
            voce.dettaglio = f"PDF illeggibile: {exc!r}"
            continue

        if analisi.stato != "ok":
            voce.esito, voce.dettaglio = analisi.stato, analisi.motivo
            continue

        valori = {r.nome_partito_raw: r.percentuale for r in analisi.risultati}
        voce.valori = valori
        slug = _slug(riga.realizzatore)
        committente = riga.committente[:150] if riga.committente else None
        motivo = _confronta_con_esistenti(db, slug, riga.data_inserimento, committente, valori, visti)
        if motivo:
            voce.esito = motivo
            continue

        mancanti = sorted(set(valori) - set(partiti))
        if mancanti:
            voce.dettaglio = "partiti non presenti in DB, ignorati: " + ", ".join(mancanti)
        visti.append((slug, riga.data_inserimento, committente, _principali(valori)))
        voce.esito = "importato"
        if not scrivi:
            continue

        pollster = _ottieni_o_crea_pollster(db, riga.realizzatore)
        poll = Poll(
            pollster_id=pollster.id,
            data_rilevazione=riga.data_inserimento,
            data_pubblicazione=riga.data_inserimento,
            committente=committente,
            fonte=FONTE,
            url=BASE_URL,
            note=riga.titolo,
            raw_payload={"titolo": riga.titolo, "domanda": analisi.domanda},
            stato="attivo",
            inserito_da=INSERITO_DA,
        )
        poll.risultati = [
            PollResult(party_id=partiti[s].id, percentuale=v) for s, v in valori.items() if s in partiti
        ]
        db.add(poll)
        db.commit()  # uno alla volta: un'interruzione non perde quelli gia' letti

    return voci
