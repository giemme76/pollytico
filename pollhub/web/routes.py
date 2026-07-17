"""Route delle pagine HTML (sez. 7 del documento requisiti). Separate
dai router /api/* (che restano JSON puro): qui si renderizzano
template Jinja2 nello stile editoriale definito in
"Pollytico Dashboard.dc.html" (mockup fornito dall'utente).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from pollhub.db.session import get_db
from pollhub.services.dashboard_data import GIORNI_RANGE_DEFAULT, carica_dashboard
from pollhub.services.parties_data import carica_partiti
from pollhub.services.polls_data import PER_PAGINA, carica_sondaggi
from pollhub.services.pollsters_data import carica_istituti
from pollhub.services.simulator_data import carica_simulatore
from pollhub.web.nav_icons import ICONE_NAV

router = APIRouter()

_DIR_TEMPLATES = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_DIR_TEMPLATES))

# Voci della bottom nav condivisa da tutte le pagine (sez. 7). Il 3°
# elemento (chiave) individua sia la voce attiva sia l'icona SVG in
# ICONE_NAV; il 4° è il nome della route FastAPI (per generare l'href
# con `request.url_for`, che gestisce da solo un eventuale prefisso di
# mount come /pollytico su hosting condiviso) oppure None per le
# pagine ancora da fare (roadmap), mostrate come segnaposto href="#".
_VOCI_NAV = [
    ("Home", "home", "home"),
    ("Sondaggi", "sondaggi", "sondaggi"),
    ("Partiti", "partiti", "partiti"),
    ("Istituti", "istituti", "istituti"),
    ("Simulatore", "simulatore", "simulatore"),
]


def _voci_nav(request: Request, pagina_attiva: str) -> list[dict]:
    return [
        {
            "icona": ICONE_NAV[chiave],
            "etichetta": etichetta,
            "href": str(request.url_for(nome_route)) if nome_route else "#",
            "colore": "#1a1a1a" if chiave == pagina_attiva else "#8a8880",
            "peso": 700 if chiave == pagina_attiva else 500,
        }
        for etichetta, chiave, nome_route in _VOCI_NAV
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
            "voci_nav": _voci_nav(request, "home"),
        },
    )


@router.get("/sondaggi", name="sondaggi")
def sondaggi(
    request: Request,
    db: Session = Depends(get_db),
    pagina: int = Query(1, ge=1),
):
    dati = carica_sondaggi(db, pagina=pagina, per_pagina=PER_PAGINA)

    return templates.TemplateResponse(
        request,
        "sondaggi.html",
        {
            "dati": dati,
            "voci_nav": _voci_nav(request, "sondaggi"),
        },
    )


@router.get("/partiti", name="partiti")
def partiti(request: Request, db: Session = Depends(get_db)):
    dati = carica_partiti(db)

    return templates.TemplateResponse(
        request,
        "partiti.html",
        {
            "dati": dati,
            "voci_nav": _voci_nav(request, "partiti"),
        },
    )


@router.get("/istituti", name="istituti")
def istituti(request: Request, db: Session = Depends(get_db)):
    dati = carica_istituti(db)

    return templates.TemplateResponse(
        request,
        "istituti.html",
        {
            "dati": dati,
            "voci_nav": _voci_nav(request, "istituti"),
        },
    )


@router.get("/simulatore", name="simulatore")
def simulatore(request: Request, db: Session = Depends(get_db)):
    # I valori arrivano come query string (form GET p_<sigla>=<percentuale>)
    # invece che parametri tipizzati: le sigle dei partiti sono dati,
    # non note a tempo di scrittura del codice, quindi non possono
    # essere singoli parametri Query() come altrove in questo file.
    override: dict[str, float] = {}
    for chiave, valore in request.query_params.items():
        if not chiave.startswith("p_"):
            continue
        try:
            override[chiave[2:]] = float(valore.replace(",", "."))
        except ValueError:
            continue

    dati = carica_simulatore(db, override=override)

    return templates.TemplateResponse(
        request,
        "simulatore.html",
        {
            "dati": dati,
            "voci_nav": _voci_nav(request, "simulatore"),
        },
    )


# Nomi delle route "pagina" che compaiono nella sitemap: tutte quelle
# con contenuto pubblico indicizzabile. Tenuta come lista esplicita
# (non derivata da _VOCI_NAV) perché in futuro potrebbero esserci
# pagine indicizzabili senza voce nella bottom nav (es. dettaglio
# singolo sondaggio/partito/istituto).
_NOMI_ROUTE_SITEMAP = ["home", "sondaggi", "partiti", "istituti", "simulatore"]


@router.get("/robots.txt", include_in_schema=False)
def robots_txt(request: Request) -> PlainTextResponse:
    contenuto = f"User-agent: *\nAllow: /\n\nSitemap: {request.url_for('sitemap')}\n"
    return PlainTextResponse(contenuto)


@router.get("/sitemap.xml", name="sitemap", include_in_schema=False)
def sitemap_xml(request: Request) -> Response:
    righe = "\n".join(
        f"  <url><loc>{request.url_for(nome)}</loc></url>" for nome in _NOMI_ROUTE_SITEMAP
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{righe}\n"
        "</urlset>\n"
    )
    return Response(content=xml, media_type="application/xml")
