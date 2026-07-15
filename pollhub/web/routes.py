"""Route delle pagine HTML (sez. 7 del documento requisiti). Separate
dai router /api/* (che restano JSON puro): qui si renderizzano
template Jinja2 nello stile editoriale definito in
"Pollytico Dashboard.dc.html" (mockup fornito dall'utente).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.services.dashboard_data import GIORNI_RANGE_DEFAULT, carica_dashboard

router = APIRouter()

_DIR_TEMPLATES = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_DIR_TEMPLATES))

# Voci della bottom nav condivisa da tutte le pagine (sez. 7). Solo
# "Home" punta a una pagina reale per ora: le altre sono nel mockup
# originale come segnaposto (href="#") in attesa delle pagine
# partito/istituto/sondaggio/simulatore previste in roadmap.
_VOCI_NAV = [
    ("⌂", "Home", "home", "/"),
    ("≣", "Sondaggi", "sondaggi", "#"),
    ("◐", "Partiti", "partiti", "#"),
    ("▦", "Istituti", "istituti", "#"),
    ("⎘", "Simulatore", "simulatore", "#"),
]


def _voci_nav(pagina_attiva: str) -> list[dict]:
    return [
        {
            "icona": icona,
            "etichetta": etichetta,
            "href": href,
            "colore": "#1a1a1a" if chiave == pagina_attiva else "#8a8880",
            "peso": 700 if chiave == pagina_attiva else 500,
        }
        for icona, etichetta, chiave, href in _VOCI_NAV
    ]


@router.get("/", name="home")
def home(
    request: Request,
    db: Session = Depends(get_db),
    giorni_range: int = Query(GIORNI_RANGE_DEFAULT, alias="range"),
):
    dati = carica_dashboard(db, giorni_range=giorni_range)

    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "dati": dati,
            "voci_nav": _voci_nav("home"),
        },
    )
