"""Entry point FastAPI. Monta i router REST definiti in sez. 8
del documento requisiti: /api/polls, /api/poll/{id}, /api/aggregate,
/api/trend/{sigla}, /api/pollsters, /api/parties.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from pollhub.web.routes import router as web_router

from . import admin, auth, parties, pollsters, polls, trends

app = FastAPI(title="PollHub Italia API", version="0.1.0")

_DIR_STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
app.mount("/static", StaticFiles(directory=str(_DIR_STATIC)), name="static")

# Migrazione dominio (luglio 2026): il sito viveva su
# https://giemme76.com/pollytico/, ora il dominio principale è
# pollytico.it. Redirect 301 permanente per non perdere link/SEO già
# accumulati sul vecchio indirizzo — Passenger su cPanel strippa già il
# prefisso "/pollytico/" prima che la richiesta arrivi qui (Application
# URL impostata come sottocartella), quindi request.url.path è già
# "pulito" ed è sufficiente ricostruire l'URL sul nuovo dominio senza
# nessuna manipolazione di prefisso.
_DOMINI_LEGACY = {"giemme76.com", "www.giemme76.com"}
_DOMINIO_PRINCIPALE = "pollytico.it"


@app.middleware("http")
async def redirect_dominio_legacy(request: Request, call_next):
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host in _DOMINI_LEGACY:
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(
            url=f"https://{_DOMINIO_PRINCIPALE}{request.url.path}{query}",
            status_code=301,
        )
    return await call_next(request)


app.include_router(web_router, tags=["web"])
app.include_router(polls.router, prefix="/api", tags=["polls"])
app.include_router(parties.router, prefix="/api", tags=["parties"])
app.include_router(pollsters.router, prefix="/api", tags=["pollsters"])
app.include_router(trends.router, prefix="/api", tags=["trends"])
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
