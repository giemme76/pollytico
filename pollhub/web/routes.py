"""Route delle pagine HTML (sez. 7 del documento requisiti). Separate
dai router /api/* (che restano JSON puro): qui si renderizzano
template Jinja2 con Bootstrap 5 + Chart.js da CDN, come da architettura
scelta per l'MVP (API REST + React resta un'opzione per il futuro).
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.services.dashboard_data import carica_dati_home, carica_serie_trend

router = APIRouter()

_DIR_TEMPLATES = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_DIR_TEMPLATES))

# Partiti mostrati nel grafico di trend della home: i principali per
# semplicità di lettura (troppi partiti insieme rendono il grafico
# illeggibile). TODO: rendere configurabile/selezionabile dall'utente.
SIGLE_TREND_HOME = ["FDI", "PD", "M5S", "LEGA", "FI", "AVS"]


@router.get("/", name="home")
def home(request: Request, db: Session = Depends(get_db)):
    dati = carica_dati_home(db)
    serie_trend = carica_serie_trend(db, SIGLE_TREND_HOME) if dati.ha_dati else {}
    colori_partiti = {p.sigla: p.colore for p in dati.partiti}

    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "dati": dati,
            "serie_trend_json": json.dumps(serie_trend),
            "colori_partiti_json": json.dumps(colori_partiti),
        },
    )
