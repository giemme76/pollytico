from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.poll import Poll

router = APIRouter()


@router.get("/polls")
def lista_sondaggi(db: Session = Depends(get_db)) -> list[dict]:
    # TODO: paginazione, filtri per data/istituto/partito
    polls = db.query(Poll).order_by(Poll.data_rilevazione.desc()).limit(100).all()
    return [{"id": p.id, "data_rilevazione": p.data_rilevazione.isoformat()} for p in polls]


@router.get("/poll/{poll_id}")
def dettaglio_sondaggio(poll_id: int, db: Session = Depends(get_db)) -> dict:
    poll = db.get(Poll, poll_id)
    if poll is None:
        raise HTTPException(status_code=404, detail="Sondaggio non trovato")
    return {
        "id": poll.id,
        "data_rilevazione": poll.data_rilevazione.isoformat(),
        "fonte": poll.fonte,
        "risultati": [
            {"party_id": r.party_id, "percentuale": float(r.percentuale)}
            for r in poll.risultati
        ],
    }
