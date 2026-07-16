"""Query dedicate alla pagina "Partiti": ogni singolo partito con la
sua media pesata attuale e il delta vs 30gg fa, raggruppati per
coalizione (stesso raggruppamento reale usato nella dashboard Home,
vedi dashboard_data.py) — un partito che al momento non ha ancora un
aggregato valido viene comunque elencato con valore "—" invece di
sparire, così la pagina resta un censimento completo dei partiti
tracciati e non solo di quelli con dati recenti."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from pollhub.models.aggregate import Aggregate
from pollhub.models.party import Coalition, Party
from pollhub.services.formatting import formatta_data_breve
from pollhub.services.trend_helpers import data_piu_vicina, delta_etichetta_colore

_NOME_GRUPPO_INDIPENDENTI = "Indipendenti"
_COLORE_GRUPPO_INDIPENDENTI = "#8a8880"


@dataclass
class RigaPartito:
    sigla: str
    nome: str
    colore: str
    valore: str
    larghezza_barra: int
    delta_etichetta: str
    delta_colore: str


@dataclass
class GruppoCoalizione:
    nome: str
    colore: str
    partiti: list[RigaPartito] = field(default_factory=list)


@dataclass
class DatiPartiti:
    ha_dati: bool
    ultimo_aggiornamento: str
    gruppi: list[GruppoCoalizione] = field(default_factory=list)


def _valori_partiti_a_data(db: Session, data_riferimento: date) -> dict[int, float]:
    righe = (
        db.query(Aggregate.party_id, Aggregate.media_pesata)
        .filter(Aggregate.data == data_riferimento)
        .all()
    )
    return {party_id: float(mp) for party_id, mp in righe if mp is not None}


def carica_partiti(db: Session) -> DatiPartiti:
    """Costruisce l'elenco per la pagina "Partiti", nella forma già
    pronta per il template, sullo stesso modello di `carica_dashboard`
    (stringhe formattate, nessuna logica lasciata a Jinja2)."""
    ultima_data = db.query(func.max(Aggregate.data)).scalar()
    if ultima_data is None:
        return DatiPartiti(ha_dati=False, ultimo_aggiornamento="—")

    valori_oggi = _valori_partiti_a_data(db, ultima_data)
    data_30 = data_piu_vicina(db, ultima_data - timedelta(days=30))
    valori_30 = _valori_partiti_a_data(db, data_30) if data_30 else {}

    parties = (
        db.query(Party, Coalition)
        .outerjoin(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Party.attivo.is_(True))
        .all()
    )
    if not parties:
        return DatiPartiti(ha_dati=False, ultimo_aggiornamento="—")

    gruppi_per_nome: dict[str, GruppoCoalizione] = {}
    totale_gruppo: dict[str, float] = {}

    for party, coalizione in parties:
        if coalizione is not None and coalizione.attivo:
            nome_gruppo = coalizione.nome
            colore_gruppo = coalizione.colore or "#888888"
        else:
            nome_gruppo = _NOME_GRUPPO_INDIPENDENTI
            colore_gruppo = _COLORE_GRUPPO_INDIPENDENTI

        valore_oggi = valori_oggi.get(party.id)
        valore_30 = valori_30.get(party.id)
        delta = (valore_oggi - valore_30) if (valore_oggi is not None and valore_30 is not None) else None
        etichetta, colore_delta = delta_etichetta_colore(delta)

        gruppo = gruppi_per_nome.setdefault(nome_gruppo, GruppoCoalizione(nome=nome_gruppo, colore=colore_gruppo))
        gruppo.partiti.append(
            RigaPartito(
                sigla=party.sigla,
                nome=party.nome,
                colore=party.colore or colore_gruppo,
                valore=f"{valore_oggi:.1f}" if valore_oggi is not None else "—",
                larghezza_barra=min(int(valore_oggi), 100) if valore_oggi is not None else 0,
                delta_etichetta=etichetta,
                delta_colore=colore_delta,
            )
        )
        totale_gruppo[nome_gruppo] = totale_gruppo.get(nome_gruppo, 0.0) + (valore_oggi or 0.0)

    for gruppo in gruppi_per_nome.values():
        gruppo.partiti.sort(key=lambda r: float(r.valore) if r.valore != "—" else -1.0, reverse=True)

    # Ordine dei gruppi: per media pesata totale decrescente, con gli
    # "Indipendenti" (partiti fuori da qualunque coalizione) sempre in
    # coda, indipendentemente dal loro totale — sono singoli partiti,
    # non un blocco politico da confrontare con le coalizioni vere.
    nomi_coalizioni_vere = [n for n in gruppi_per_nome if n != _NOME_GRUPPO_INDIPENDENTI]
    nomi_ordinati = sorted(nomi_coalizioni_vere, key=lambda n: totale_gruppo.get(n, 0.0), reverse=True)
    if _NOME_GRUPPO_INDIPENDENTI in gruppi_per_nome:
        nomi_ordinati.append(_NOME_GRUPPO_INDIPENDENTI)

    return DatiPartiti(
        ha_dati=True,
        ultimo_aggiornamento=formatta_data_breve(ultima_data),
        gruppi=[gruppi_per_nome[n] for n in nomi_ordinati],
    )
