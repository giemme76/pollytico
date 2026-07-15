"""Entry point FastAPI. Monta i router REST definiti in sez. 8
del documento requisiti: /api/polls, /api/poll/{id}, /api/aggregate,
/api/trend/{sigla}, /api/pollsters, /api/parties.
"""

from __future__ import annotations

from fastapi import FastAPI

from pollhub.web.routes import router as web_router

from . import admin, auth, parties, pollsters, polls, trends

app = FastAPI(title="PollHub Italia API", version="0.1.0")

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
