from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.aggregate import Aggregate
from pollhub.models.party import Party

router = APIRouter()


@router.get("/trend/{sigla}")
def trend_partito(sigla: str, db: Session = Depends(get_db)) -> list[dict]:
    partito = db.query(Party).filter(Party.sigla == sigla.upper()).first()
    if partito is None:
        raise HTTPException(status_code=404, detail="Partito non trovato")
    righe = (
        db.query(Aggregate)
        .filter(Aggregate.party_id == partito.id)
        .order_by(Aggregate.data.asc())
        .all()
    )
    return [
        {
            "data": r.data.isoformat(),
            "media": float(r.media) if r.media is not None else None,
            "media_pesata": float(r.media_pesata) if r.media_pesata is not None else None,
            "trend7": float(r.trend7) if r.trend7 is not None else None,
            "trend30": float(r.trend30) if r.trend30 is not None else None,
            "trend90": float(r.trend90) if r.trend90 is not None else None,
        }
        for r in righe
    ]


@router.get("/aggregate")
def aggregato_ultimo(db: Session = Depends(get_db)) -> list[dict]:
    ultima_data = db.query(Aggregate.data).order_by(Aggregate.data.desc()).limit(1).scalar()
    if ultima_data is None:
        return []
    righe = db.query(Aggregate).filter(Aggregate.data == ultima_data).all()
    return [
        {
            "party_id": r.party_id,
            "media_pesata": float(r.media_pesata) if r.media_pesata is not None else None,
        }
        for r in righe
    ]
