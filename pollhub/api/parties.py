from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.party import Party

router = APIRouter()


@router.get("/parties")
def lista_partiti(db: Session = Depends(get_db)) -> list[dict]:
    partiti = db.query(Party).filter(Party.attivo.is_(True)).all()
    return [{"sigla": p.sigla, "nome": p.nome, "colore": p.colore} for p in partiti]
