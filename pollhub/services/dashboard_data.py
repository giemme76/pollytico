"""Query dedicate alla dashboard Home (sez. 7 del documento requisiti):
media nazionale, ultimi sondaggi, coalizioni. Separate dalle route web
per essere testabili senza dover passare da Jinja2/FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from pollhub.models.aggregate import Aggregate
from pollhub.models.party import Coalition, Party
from pollhub.models.poll import Poll
from pollhub.models.pollster import Pollster


@dataclass
class RigaPartito:
    sigla: str
    nome: str
    colore: str | None
    media_pesata: float | None
    trend7: float | None


@dataclass
class RigaCoalizione:
    nome: str
    colore: str | None
    totale: float


@dataclass
class RigaSondaggio:
    pollster_nome: str
    data_rilevazione: date
    campione: int | None


@dataclass
class DatiHome:
    ultima_data: date | None
    partiti: list[RigaPartito] = field(default_factory=list)
    coalizioni: list[RigaCoalizione] = field(default_factory=list)
    ultimi_sondaggi: list[RigaSondaggio] = field(default_factory=list)
    n_sondaggi_12_mesi: int = 0

    @property
    def ha_dati(self) -> bool:
        return self.ultima_data is not None


def _partiti_ultima_rilevazione(db: Session, ultima_data: date) -> list[RigaPartito]:
    righe = (
        db.query(Aggregate, Party)
        .join(Party, Aggregate.party_id == Party.id)
        .filter(Aggregate.data == ultima_data)
        .filter(Party.attivo.is_(True))
        .order_by(Aggregate.media_pesata.desc().nullslast())
        .all()
    )
    return [
        RigaPartito(
            sigla=p.sigla,
            nome=p.nome,
            colore=p.colore,
            media_pesata=float(agg.media_pesata) if agg.media_pesata is not None else None,
            trend7=float(agg.trend7) if agg.trend7 is not None else None,
        )
        for agg, p in righe
    ]


def _coalizioni_da_partiti(db: Session, partiti: list[RigaPartito]) -> list[RigaCoalizione]:
    """Somma le medie pesate dei partiti già caricati, raggruppate per
    coalizione. Fatto in Python sui dati già in memoria invece che con
    una seconda query, perché il numero di partiti è piccolo (decine)."""
    mappa_coalizione_per_sigla = {
        p.sigla: c.nome
        for p, c in (
            db.query(Party, Coalition)
            .join(Coalition, Party.coalizione_id == Coalition.id)
            .all()
        )
    }
    mappa_colore = {c.nome: c.colore for c in db.query(Coalition).all()}

    totali: dict[str, float] = {}
    for riga in partiti:
        if riga.media_pesata is None:
            continue
        nome_coalizione = mappa_coalizione_per_sigla.get(riga.sigla)
        if nome_coalizione is None:
            continue  # partito senza coalizione (corre da solo): non entra nel riepilogo coalizioni
        totali[nome_coalizione] = totali.get(nome_coalizione, 0.0) + riga.media_pesata

    return [
        RigaCoalizione(nome=nome, colore=mappa_colore.get(nome), totale=round(totale, 2))
        for nome, totale in sorted(totali.items(), key=lambda kv: kv[1], reverse=True)
    ]


def carica_dati_home(db: Session, n_ultimi_sondaggi: int = 8) -> DatiHome:
    ultima_data = db.query(func.max(Aggregate.data)).scalar()

    if ultima_data is None:
        # Nessun aggregato ancora calcolato (es. cron appena impostati):
        # la pagina deve mostrare uno stato vuoto, non andare in errore.
        return DatiHome(ultima_data=None)

    partiti = _partiti_ultima_rilevazione(db, ultima_data)
    coalizioni = _coalizioni_da_partiti(db, partiti)

    sondaggi_righe = (
        db.query(Poll, Pollster)
        .join(Pollster, Poll.pollster_id == Pollster.id)
        .filter(Poll.stato == "attivo")
        .order_by(Poll.data_rilevazione.desc())
        .limit(n_ultimi_sondaggi)
        .all()
    )
    ultimi_sondaggi = [
        RigaSondaggio(
            pollster_nome=pollster.nome,
            data_rilevazione=poll.data_rilevazione,
            campione=poll.campione,
        )
        for poll, pollster in sondaggi_righe
    ]

    un_anno_fa = date(ultima_data.year - 1, ultima_data.month, ultima_data.day)
    n_sondaggi_12_mesi = (
        db.query(Poll)
        .filter(Poll.stato == "attivo")
        .filter(Poll.data_rilevazione >= un_anno_fa)
        .count()
    )

    return DatiHome(
        ultima_data=ultima_data,
        partiti=partiti,
        coalizioni=coalizioni,
        ultimi_sondaggi=ultimi_sondaggi,
        n_sondaggi_12_mesi=n_sondaggi_12_mesi,
    )


def carica_serie_trend(db: Session, sigle_partiti: list[str], giorni: int = 180) -> dict[str, list[dict]]:
    """Serie storica media_pesata per il grafico, una lista di
    {data, valore} per ogni sigla richiesta. Usato dal grafico Chart.js
    in home.html."""
    ultima_data = db.query(func.max(Aggregate.data)).scalar()
    if ultima_data is None:
        return {}

    soglia = ultima_data - timedelta(days=giorni)

    righe = (
        db.query(Aggregate, Party)
        .join(Party, Aggregate.party_id == Party.id)
        .filter(Party.sigla.in_(sigle_partiti))
        .filter(Aggregate.data >= soglia)
        .order_by(Aggregate.data.asc())
        .all()
    )

    serie: dict[str, list[dict]] = {sigla: [] for sigla in sigle_partiti}
    for agg, p in righe:
        if agg.media_pesata is None:
            continue
        serie[p.sigla].append({"data": agg.data.isoformat(), "valore": float(agg.media_pesata)})
    return serie
