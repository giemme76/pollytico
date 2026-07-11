"""Endpoint amministrativi (sez. 13): modifica sondaggi, eliminazione
duplicati, gestione partiti/istituti, log crawler, stato scheduler.
Protetti da JWT: 'editor' può leggere e correggere dati, solo 'admin'
può cancellare sondaggi o gestire utenti/istituti.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.crawler_run import CrawlerRun
from pollhub.models.poll import Poll
from pollhub.services.auth import richiedi_ruolo

router = APIRouter()


@router.get("/crawler-log", dependencies=[Depends(richiedi_ruolo("admin", "editor"))])
def log_crawler(db: Session = Depends(get_db)) -> list[dict]:
    run = (
        db.query(CrawlerRun)
        .order_by(CrawlerRun.iniziato_il.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": r.id,
            "pollster_id": r.pollster_id,
            "tipo_job": r.tipo_job,
            "iniziato_il": r.iniziato_il.isoformat() if r.iniziato_il else None,
            "terminato_il": r.terminato_il.isoformat() if r.terminato_il else None,
            "stato": r.stato,
            "nuovi_sondaggi": r.nuovi_sondaggi,
            "messaggio": r.messaggio,
        }
        for r in run
    ]


@router.delete("/polls/{poll_id}", dependencies=[Depends(richiedi_ruolo("admin"))])
def elimina_sondaggio(poll_id: int, db: Session = Depends(get_db)) -> dict:
    poll = db.get(Poll, poll_id)
    if poll is not None:
        db.delete(poll)
        db.commit()
    return {"ok": True}


@router.patch("/polls/{poll_id}/stato", dependencies=[Depends(richiedi_ruolo("admin", "editor"))])
def cambia_stato_sondaggio(poll_id: int, stato: str, db: Session = Depends(get_db)) -> dict:
    """Permette a un editor di marcare un sondaggio come 'duplicato' o
    'escluso' senza cancellarlo fisicamente (solo un admin può cancellare
    davvero, vedi DELETE sopra): mantiene lo storico per audit."""
    valori_ammessi = {"attivo", "duplicato", "escluso"}
    if stato not in valori_ammessi:
        return {"ok": False, "errore": f"stato deve essere uno tra {sorted(valori_ammessi)}"}
    poll = db.get(Poll, poll_id)
    if poll is None:
        return {"ok": False, "errore": "sondaggio non trovato"}
    poll.stato = stato
    db.add(poll)
    db.commit()
    return {"ok": True}
