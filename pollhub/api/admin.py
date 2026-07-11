"""Endpoint amministrativi (sez. 13): login, modifica sondaggi,
eliminazione duplicati, gestione partiti/istituti, log crawler,
stato scheduler. Ruoli: admin, editor.

TODO: aggiungere autenticazione (es. OAuth2PasswordBearer + JWT) e
autorizzazione per ruolo prima di esporre in produzione.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.poll import Poll

router = APIRouter()


@router.get("/crawler-log")
def log_crawler(db: Session = Depends(get_db)) -> list[dict]:
    # TODO: leggere da crawler_runs
    return []


@router.delete("/polls/{poll_id}")
def elimina_sondaggio(poll_id: int, db: Session = Depends(get_db)) -> dict:
    poll = db.get(Poll, poll_id)
    if poll is not None:
        db.delete(poll)
        db.commit()
    return {"ok": True}
