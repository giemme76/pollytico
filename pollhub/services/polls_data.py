"""Query dedicate alla pagina "Sondaggi": elenco paginato di tutti i
sondaggi attivi, con il dettaglio partito-per-partito (non solo il
totale per coalizione, a differenza delle card "Ultimi sondaggi" della
home: qui l'utente è già entrato per vedere il dettaglio, quindi ha
senso mostrare subito ogni partito con la propria percentuale)."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func
from sqlalchemy.orm import Session

from pollhub.models.party import Coalition, Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from pollhub.services.formatting import formatta_data_breve, formatta_intero_migliaia

PER_PAGINA = 20


@dataclass
class RisultatoPartito:
    sigla: str
    valore: str
    colore: str


@dataclass
class SondaggioRiga:
    id: int
    istituto: str
    data: str
    committente: str
    campione: str
    metodo: str
    fonte: str | None
    url: str | None
    # Non tutte le fonti li dichiarano (vedi models/poll.py): None se
    # l'istituto non li riporta, invece di un fuorviante "0%".
    indecisi: str | None = None
    affluenza: str | None = None
    risultati: list[RisultatoPartito] = field(default_factory=list)


@dataclass
class DatiSondaggi:
    sondaggi: list[SondaggioRiga] = field(default_factory=list)
    pagina: int = 1
    pagine_totali: int = 1
    numero_totale: int = 0


def _pagine_totali(numero_totale: int, per_pagina: int) -> int:
    return max(1, -(-numero_totale // per_pagina))


def _risultati_per_poll(db: Session, poll_ids: list[int]) -> dict[int, list[RisultatoPartito]]:
    if not poll_ids:
        return {}
    righe = (
        db.query(
            PollResult.poll_id,
            PollResult.percentuale,
            Party.sigla,
            Party.colore,
            Coalition.colore,
        )
        .join(Party, PollResult.party_id == Party.id)
        .outerjoin(Coalition, Party.coalizione_id == Coalition.id)
        .filter(PollResult.poll_id.in_(poll_ids))
        .all()
    )
    per_poll: dict[int, list[RisultatoPartito]] = {}
    for poll_id, percentuale, sigla, colore_partito, colore_coalizione in righe:
        per_poll.setdefault(poll_id, []).append(
            RisultatoPartito(
                sigla=sigla,
                valore=f"{float(percentuale):.1f}",
                colore=colore_partito or colore_coalizione or "#888888",
            )
        )
    for lista in per_poll.values():
        lista.sort(key=lambda r: float(r.valore), reverse=True)
    return per_poll


def carica_sondaggi(db: Session, pagina: int = 1, per_pagina: int = PER_PAGINA) -> DatiSondaggi:
    """Costruisce l'elenco paginato per la pagina "Sondaggi", nella
    forma già pronta per il template (stringhe formattate), sullo
    stesso modello di `carica_dashboard`."""
    if pagina < 1:
        pagina = 1

    numero_totale = (
        db.query(func.count(Poll.id)).filter(Poll.stato == "attivo").scalar() or 0
    )
    pagine_totali = _pagine_totali(numero_totale, per_pagina)
    if pagina > pagine_totali:
        pagina = pagine_totali

    poll_rows = (
        db.query(Poll, Pollster)
        .join(Pollster, Poll.pollster_id == Pollster.id)
        .filter(Poll.stato == "attivo")
        .order_by(Poll.data_rilevazione.desc(), Poll.id.desc())
        .offset((pagina - 1) * per_pagina)
        .limit(per_pagina)
        .all()
    )

    poll_ids = [poll.id for poll, _ in poll_rows]
    risultati_per_poll = _risultati_per_poll(db, poll_ids)

    sondaggi = [
        SondaggioRiga(
            id=poll.id,
            istituto=pollster.nome,
            data=formatta_data_breve(poll.data_rilevazione),
            committente=poll.committente or "—",
            campione=formatta_intero_migliaia(poll.campione) if poll.campione else "—",
            metodo=poll.metodo or "—",
            fonte=poll.fonte,
            url=poll.url,
            indecisi=f"{float(poll.indecisi):.0f}" if poll.indecisi is not None else None,
            affluenza=f"{float(poll.affluenza):.0f}" if poll.affluenza is not None else None,
            risultati=risultati_per_poll.get(poll.id, []),
        )
        for poll, pollster in poll_rows
    ]

    return DatiSondaggi(
        sondaggi=sondaggi,
        pagina=pagina,
        pagine_totali=pagine_totali,
        numero_totale=numero_totale,
    )
