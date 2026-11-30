"""Inserimento manuale di un sondaggio (stopgap quando la fonte
automatica è ferma, es. mirror del registro nazionale non aggiornato).

Usato da scripts/aggiungi_sondaggio.py. Diversamente dai crawler è
volutamente rigido: un partito sconosciuto è un errore, non viene
ignorato in silenzio, perché qui i dati li digita una persona e un
refuso deve emergere subito.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from pollhub.models.party import Party
from pollhub.models.poll import Poll, PollResult
from pollhub.scheduler.jobs import _ottieni_o_crea_pollster, _sondaggio_gia_presente
from pollhub.services.normalization import UnknownPartyAliasError, carica_mappa_alias, normalizza_partito

# Virgola come separatore tra coppie solo se seguita da una non-cifra
# (es. "FDI=28.5, PD=20.9" o "...,+EU=1.2"); in "28,5" resta decimale.
_SEPARATORE_COPPIE = re.compile(r"[;\s]+|,(?=\s*[^\d\s])")


class InserimentoManualeError(ValueError):
    """Dati non validi: il messaggio è pensato per essere mostrato a chi lancia lo script."""


@dataclass
class EsitoInserimento:
    inserito: bool
    motivo: str
    poll_id: int | None = None
    n_risultati: int = 0


def parse_percentuali(testo: str) -> dict[str, float]:
    """'FDI=28.5 PD=20.9; M5S=12,4' -> {'FDI': 28.5, 'PD': 20.9, 'M5S': 12.4}."""
    risultato: dict[str, float] = {}
    for coppia in _SEPARATORE_COPPIE.split(testo.strip()):
        if not coppia:
            continue
        if "=" not in coppia:
            raise InserimentoManualeError(f"Formato non valido '{coppia}': usa SIGLA=valore (es. FDI=28.5)")
        nome, valore = coppia.split("=", 1)
        try:
            numero = float(valore.replace(",", "."))
        except ValueError:
            raise InserimentoManualeError(f"Valore non numerico per {nome.strip()}: '{valore}'") from None
        if not 0 <= numero <= 100:
            raise InserimentoManualeError(f"Percentuale fuori intervallo per {nome.strip()}: {numero}")
        risultato[nome.strip()] = numero
    if not risultato:
        raise InserimentoManualeError("Nessuna percentuale indicata")
    return risultato


def _trova_partito(db: Session, nome: str, mappa_alias: dict[str, str]) -> Party | None:
    partito = db.query(Party).filter(Party.sigla.ilike(nome)).first()
    if partito is not None:
        return partito
    try:
        sigla = normalizza_partito(nome, mappa_alias)
    except UnknownPartyAliasError:
        return None
    return db.query(Party).filter(Party.sigla == sigla).first()


def inserisci_sondaggio_manuale(
    db: Session,
    *,
    istituto: str,
    data: date,
    percentuali: dict[str, float],
    committente: str | None = None,
    campione: int | None = None,
    indecisi: float | None = None,
    affluenza: float | None = None,
    url: str | None = None,
) -> EsitoInserimento:
    """Inserisce un sondaggio e i suoi risultati. Idempotente: se esiste
    già (stesso istituto, data e committente) non fa nulla."""
    mappa_alias = carica_mappa_alias(db)
    partiti: list[tuple[Party, float]] = []
    sconosciuti = []
    for nome, valore in percentuali.items():
        partito = _trova_partito(db, nome, mappa_alias)
        if partito is None:
            sconosciuti.append(nome)
        else:
            partiti.append((partito, valore))
    if sconosciuti:
        raise InserimentoManualeError("Partiti non riconosciuti: " + ", ".join(sorted(sconosciuti)))

    pollster = _ottieni_o_crea_pollster(db, istituto)
    if _sondaggio_gia_presente(db, pollster.id, data, committente):
        return EsitoInserimento(inserito=False, motivo="già presente (stesso istituto, data e committente)")

    poll = Poll(
        pollster_id=pollster.id,
        data_rilevazione=data,
        data_pubblicazione=data,
        committente=committente,
        campione=campione,
        fonte="Inserimento manuale",
        url=url,
        indecisi=indecisi,
        affluenza=affluenza,
        stato="attivo",
        inserito_da="manuale",
    )
    for partito, valore in partiti:
        poll.risultati.append(PollResult(party_id=partito.id, percentuale=valore))
    db.add(poll)
    db.commit()
    return EsitoInserimento(inserito=True, motivo="inserito", poll_id=poll.id, n_risultati=len(partiti))
