"""Autenticazione e autorizzazione per l'area amministrativa (sez. 13).

Login con email/password (hash bcrypt) -> token JWT a scadenza breve.
Ogni endpoint protetto dichiara i ruoli ammessi tramite `richiedi_ruolo`,
mai un controllo ad-hoc sparso nei singoli handler.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.models.user import User

# In produzione SECRET_KEY DEVE arrivare da variabile d'ambiente (.env,
# mai committata). Il default qui sotto esiste solo per non far esplodere
# l'app in sviluppo locale senza .env configurato.
SECRET_KEY = os.environ.get("SECRET_KEY", "changeme-in-dot-env")
ALGORITMO = "HS256"
MINUTI_SCADENZA_TOKEN = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

RUOLI_VALIDI = {"admin", "editor"}


def hash_password(password_in_chiaro: str) -> str:
    return _pwd_context.hash(password_in_chiaro)


def verifica_password(password_in_chiaro: str, password_hash: str) -> bool:
    return _pwd_context.verify(password_in_chiaro, password_hash)


def crea_access_token(*, sub: str, ruolo: str, scadenza: timedelta | None = None) -> str:
    scadenza = scadenza or timedelta(minutes=MINUTI_SCADENZA_TOKEN)
    payload = {
        "sub": sub,
        "ruolo": ruolo,
        "exp": datetime.now(timezone.utc) + scadenza,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITMO)


def _decodifica_token(token: str) -> dict:
    credenziali_non_valide = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token non valido o scaduto",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITMO])
    except JWTError as exc:
        raise credenziali_non_valide from exc
    if payload.get("sub") is None or payload.get("ruolo") not in RUOLI_VALIDI:
        raise credenziali_non_valide
    return payload


def autentica_utente(db: Session, email: str, password_in_chiaro: str) -> User | None:
    """Restituisce l'utente se email/password sono corretti e l'account è
    attivo, altrimenti None (mai un dettaglio su QUALE dei due sia sbagliato,
    per non facilitare l'enumerazione delle email registrate)."""
    utente = db.query(User).filter(User.email == email).first()
    if utente is None or not utente.attivo:
        return None
    if not verifica_password(password_in_chiaro, utente.password_hash):
        return None
    return utente


def get_utente_corrente(
    token: str = Depends(_oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    payload = _decodifica_token(token)
    utente = db.query(User).filter(User.email == payload["sub"]).first()
    if utente is None or not utente.attivo:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Utente non valido")
    return utente


def richiedi_ruolo(*ruoli_ammessi: str):
    """Dependency factory: Depends(richiedi_ruolo('admin')) o
    Depends(richiedi_ruolo('admin', 'editor')). Verifica il ruolo dal
    token (non ri-query il DB), così la revoca di un ruolo ha effetto
    dal prossimo login, non a metà sessione: è una scelta esplicita per
    tenere l'autorizzazione stateless, coerente con l'uso di JWT."""

    def _dependency(token: str = Depends(_oauth2_scheme)) -> dict:
        payload = _decodifica_token(token)
        if payload["ruolo"] not in ruoli_ammessi:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Non hai i permessi per questa operazione",
            )
        return payload

    return _dependency
