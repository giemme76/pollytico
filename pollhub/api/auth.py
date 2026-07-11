"""Login per l'area amministrativa. Restituisce un token JWT da passare
come `Authorization: Bearer <token>` sugli endpoint protetti."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.services.auth import autentica_utente, crea_access_token

router = APIRouter()


@router.post("/login")
def login(
    form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
) -> dict:
    utente = autentica_utente(db, form_data.username, form_data.password)
    if utente is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o password non corretti",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = crea_access_token(sub=utente.email, ruolo=utente.ruolo)
    return {"access_token": token, "token_type": "bearer", "ruolo": utente.ruolo}
