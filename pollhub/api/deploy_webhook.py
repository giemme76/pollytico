"""Webhook GitHub per il deploy automatico su cPanel.

GitHub chiama `POST /api/deploy-webhook` a ogni push; se la firma HMAC è
valida e il push è su `main`, parte `scripts/deploy.sh` in un processo
staccato (pull, eventuale `pip install`, riavvio Passenger). La risposta
torna subito: il riavvio ucciderebbe altrimenti il processo che sta
rispondendo.

Richiede `DEPLOY_WEBHOOK_SECRET` nel `.env`: senza, l'endpoint risponde
503 e non fa nulla (mai un endpoint di deploy aperto per default).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

router = APIRouter()

_RADICE = Path(__file__).resolve().parent.parent.parent
_SCRIPT_DEPLOY = _RADICE / "scripts" / "deploy.sh"
_BRANCH = "refs/heads/main"


def _firma_valida(segreto: str, corpo: bytes, intestazione: str | None) -> bool:
    """Confronta in tempo costante la firma `sha256=<hex>` inviata da
    GitHub (X-Hub-Signature-256) con quella calcolata sul corpo grezzo."""
    if not intestazione or not intestazione.startswith("sha256="):
        return False
    attesa = hmac.new(segreto.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attesa, intestazione.removeprefix("sha256="))


def _avvia_deploy() -> None:
    """Lancia scripts/deploy.sh staccato dal processo corrente (nuova
    sessione): sopravvive al riavvio di Passenger che il deploy stesso
    provoca. Il Python del venv in uso viene passato allo script."""
    env = {**os.environ, "PYTHON": sys.executable}
    subprocess.Popen(
        ["bash", str(_SCRIPT_DEPLOY)],
        cwd=str(_RADICE),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


@router.post("/deploy-webhook", include_in_schema=False)
async def deploy_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
):
    segreto = os.environ.get("DEPLOY_WEBHOOK_SECRET")
    if not segreto:
        raise HTTPException(status_code=503, detail="Webhook di deploy non configurato")

    corpo = await request.body()
    if not _firma_valida(segreto, corpo, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Firma non valida")

    if x_github_event == "ping":
        return {"status": "pong"}
    if x_github_event != "push":
        return {"status": "ignorato", "motivo": f"evento {x_github_event}"}

    try:
        payload = json.loads(corpo)
    except ValueError:
        raise HTTPException(status_code=400, detail="Payload non valido")
    if payload.get("ref") != _BRANCH:
        return {"status": "ignorato", "motivo": f"branch {payload.get('ref')}"}

    _avvia_deploy()
    return JSONResponse(status_code=202, content={"status": "deploy avviato"})
