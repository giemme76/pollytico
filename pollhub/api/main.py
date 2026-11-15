"""Entry point FastAPI. Monta i router REST definiti in sez. 8
del documento requisiti: /api/polls, /api/poll/{id}, /api/aggregate,
/api/trend/{sigla}, /api/pollsters, /api/parties.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from pollhub.web.routes import router as web_router

from . import admin, auth, deploy_webhook, parties, pollsters, polls, trends

app = FastAPI(title="PollHub Italia API", version="0.1.0")

_DIR_STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
app.mount("/static", StaticFiles(directory=str(_DIR_STATIC)), name="static")

# NOTA (luglio 2026): pollytico.it era stato pensato come nuovo dominio
# principale con redirect da giemme76.com/pollytico/ verso di esso, ma
# il piano di hosting ha un limite di addon domain già raggiunto. Si è
# optato invece per un redirect lato OVH (DNS) da pollytico.it verso
# https://giemme76.com/pollytico/, quindi il sito continua a essere
# servito da qui con il vecchio dominio come indirizzo definitivo — per
# questo qui NON c'è nessun redirect applicativo tra domini (ce n'era
# uno nella direzione opposta, rimosso perché avrebbe causato un loop
# infinito col redirect di OVH).

app.include_router(web_router, tags=["web"])
app.include_router(polls.router, prefix="/api", tags=["polls"])
app.include_router(parties.router, prefix="/api", tags=["parties"])
app.include_router(pollsters.router, prefix="/api", tags=["pollsters"])
app.include_router(trends.router, prefix="/api", tags=["trends"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
app.include_router(deploy_webhook.router, prefix="/api", tags=["deploy"])


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
