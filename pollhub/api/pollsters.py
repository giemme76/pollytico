from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.pollster import Pollster

router = APIRouter()


@router.get("/pollsters")
def lista_istituti(db: Session = Depends(get_db)) -> list[dict]:
    istituti = db.query(Pollster).filter(Pollster.attivo.is_(True)).all()
    return [
        {"slug": p.slug, "nome": p.nome, "affidabilita": float(p.affidabilita or 0)}
        for p in istituti
    ]
