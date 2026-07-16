"""Helper condivisi per il confronto "vs 30gg fa": usati sia dalla
dashboard Home (una riga per coalizione) sia dalla pagina Partiti (una
riga per singolo partito) — stessa logica di ricerca della data più
vicina in `aggregate` e stesso stile di etichetta/colore del delta,
estratti qui quando la seconda pagina ne ha avuto bisogno anche lei."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from pollhub.models.aggregate import Aggregate

COLORE_MUTO = "#8a8880"
COLORE_POSITIVO = "#1f7a4c"
COLORE_NEGATIVO = "#a3402f"


def data_piu_vicina(db: Session, target: date) -> date | None:
    """Ultima data <= target per cui esiste almeno un aggregato: la
    serie giornaliera può avere buchi (weekend, crawler fermo, ecc.),
    quindi il confronto "30gg fa" usa la data disponibile più vicina
    invece di assumere che esista un aggregato esatto per quel giorno."""
    riga = (
        db.query(Aggregate.data)
        .filter(Aggregate.data <= target)
        .order_by(Aggregate.data.desc())
        .first()
    )
    return riga[0] if riga else None


def delta_etichetta_colore(delta: float | None) -> tuple[str, str]:
    if delta is None:
        return "— n/d", COLORE_MUTO
    if delta > 0.05:
        return f"▲ {delta:.1f} vs 30gg", COLORE_POSITIVO
    if delta < -0.05:
        return f"▼ {abs(delta):.1f} vs 30gg", COLORE_NEGATIVO
    return "— stabile", COLORE_MUTO


def valori_partiti_a_data(db: Session, data_riferimento: date) -> dict[int, float]:
    """Media pesata di ogni partito (per party_id) a una data specifica:
    usato ovunque serva il valore attuale per singolo partito (pagina
    Partiti, Simulatore) invece che sommato per coalizione."""
    righe = (
        db.query(Aggregate.party_id, Aggregate.media_pesata)
        .filter(Aggregate.data == data_riferimento)
        .all()
    )
    return {party_id: float(mp) for party_id, mp in righe if mp is not None}


def bucket_affidabilita(valore: float) -> tuple[str, str, str]:
    """(etichetta, colore_sfondo_badge, colore_testo_badge) per un
    punteggio di affidabilità 0-100 — vedi services/reliability.py per
    come viene calcolato il punteggio stesso."""
    if valore >= 80:
        return "Alta", "rgba(31,122,76,0.12)", COLORE_POSITIVO
    if valore >= 60:
        return "Media", "rgba(201,162,39,0.15)", "#8a6d13"
    return "Bassa", "rgba(176,57,47,0.12)", COLORE_NEGATIVO
