#!/usr/bin/env python3
"""Prova di fattibilità (usa e getta): il cPanel riesce a leggere il
registro ufficiale dei sondaggi con `requests`?

NON scrive nel database. Fa 3 passi, con pause tra le richieste:
  1. home (serve per il cookie di sessione ASP.NET);
  2. elenco dei sondaggi (ListaSondaggi.aspx);
  3. il dettaglio del primo sondaggio dell'elenco.
Salva l'HTML di ogni passo in ~/registro_prova/ e stampa un riepilogo
della struttura (form, tabelle, link/postback) da incollare in chat.

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/prova_registro.py
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = sys.argv[1] if len(sys.argv) > 1 else "https://www.sondaggipoliticoelettorali.it"
CARTELLA = Path.home() / "registro_prova"
TIMEOUT = 25
PAUSA = 2.0
UA = "PollyticoBot/0.1 (+https://pollytico.it; prova di fattibilita')"

POSTBACK = re.compile(r"__doPostBack\('([^']*)','([^']*)'\)")


def salva(nome: str, resp: requests.Response) -> None:
    CARTELLA.mkdir(parents=True, exist_ok=True)
    (CARTELLA / nome).write_text(resp.text, encoding="utf-8")


def riepilogo_risposta(titolo: str, resp: requests.Response) -> None:
    print(f"\n=== {titolo} ===")
    print(f"URL finale : {resp.url}")
    print(f"Stato HTTP : {resp.status_code}  | byte: {len(resp.content)}  | tempo: {resp.elapsed.total_seconds():.1f}s")
    if resp.history:
        print("Redirect   : " + " -> ".join(f"{r.status_code} {r.headers.get('Location', '?')}" for r in resp.history))


def campi_form(soup: BeautifulSoup) -> dict[str, str]:
    """Tutti gli input del form ASP.NET (ViewState incluso) da rispedire a ogni postback."""
    dati: dict[str, str] = {}
    for campo in soup.select("form input[name]"):
        if campo.get("type") in {"submit", "button", "image", "checkbox", "radio"}:
            continue
        dati[campo["name"]] = campo.get("value", "")
    return dati


def riepilogo_pagina(soup: BeautifulSoup) -> None:
    form = soup.find("form")
    campi = campi_form(soup)
    print(f"Form       : action={form.get('action') if form else None!r} method={form.get('method') if form else None!r}")
    print("Campi nascosti: " + ", ".join(f"{k}({len(v)}c)" for k, v in campi.items()))
    for i, tabella in enumerate(soup.find_all("table")[:6]):
        righe = tabella.find_all("tr")
        intestazioni = [c.get_text(" ", strip=True) for c in righe[0].find_all(["th", "td"])] if righe else []
        print(f"Tabella {i}: id={tabella.get('id')!r} righe={len(righe)} intestazioni={intestazioni[:8]}")


def primo_link_dettaglio(soup: BeautifulSoup) -> tuple[str, str | tuple[str, str]] | None:
    """Cerca nelle righe di tabella un link al dettaglio: href normale o postback."""
    for a in soup.select("table a[href]"):
        href = a["href"]
        m = POSTBACK.search(href)
        testo = a.get_text(" ", strip=True)
        if m and re.search(r"select|dettaglio|view|edit", m.group(2), re.I):
            return testo, (m.group(1), m.group(2))
        if not href.startswith(("#", "javascript:")) and re.search(r"dettaglio|sondaggio|\bid=", href, re.I):
            return testo, href
    for a in soup.select("table a[href]"):
        m = POSTBACK.search(a["href"])
        if m:
            return a.get_text(" ", strip=True), (m.group(1), m.group(2))
    return None


def main() -> int:
    s = requests.Session()
    s.headers["User-Agent"] = UA

    try:
        home = s.get(f"{BASE}/Home.aspx?st=HOME", timeout=TIMEOUT)
    except requests.RequestException as exc:
        print(f"FALLITO al passo 1 (home): {exc!r}")
        return 1
    salva("1_home.html", home)
    riepilogo_risposta("1. Home", home)
    print("Cookie     : " + (", ".join(c.name for c in s.cookies) or "nessuno"))
    time.sleep(PAUSA)

    try:
        elenco = s.get(f"{BASE}/ListaSondaggi.aspx?st=SONDAGGI", timeout=TIMEOUT)
    except requests.RequestException as exc:
        print(f"FALLITO al passo 2 (elenco): {exc!r}")
        return 1
    salva("2_elenco.html", elenco)
    riepilogo_risposta("2. Elenco sondaggi", elenco)
    soup = BeautifulSoup(elenco.text, "html.parser")
    if "sessionended" in elenco.url:
        print("ATTENZIONE: rimandato a 'sessione scaduta': il cookie non e' bastato.")
    riepilogo_pagina(soup)
    righe = soup.select("table tr")
    for r in righe[1:4]:
        print("  riga:", [c.get_text(" ", strip=True)[:40] for c in r.find_all(["td", "th"])][:8])
    pager = [a.get_text(strip=True) + " -> " + a["href"][:60] for a in soup.select("a[href*='Page']")][:5]
    print("Paginazione:", pager or "nessun link 'Page' trovato")

    dettaglio_link = primo_link_dettaglio(soup)
    if dettaglio_link is None:
        print("\nNessun link al dettaglio trovato nell'elenco: guarda ~/registro_prova/2_elenco.html")
        return 0
    testo, destinazione = dettaglio_link
    print(f"\nPrimo dettaglio candidato: {testo!r} -> {destinazione}")
    time.sleep(PAUSA)

    try:
        if isinstance(destinazione, tuple):
            dati = campi_form(soup)
            dati["__EVENTTARGET"], dati["__EVENTARGUMENT"] = destinazione
            azione = urljoin(elenco.url, soup.find("form").get("action", ""))
            det = s.post(azione, data=dati, timeout=TIMEOUT)
        else:
            det = s.get(urljoin(elenco.url, destinazione), timeout=TIMEOUT)
    except requests.RequestException as exc:
        print(f"FALLITO al passo 3 (dettaglio): {exc!r}")
        return 1
    salva("3_dettaglio.html", det)
    riepilogo_risposta("3. Dettaglio", det)
    sd = BeautifulSoup(det.text, "html.parser")
    riepilogo_pagina(sd)
    testo_pagina = re.sub(r"\s+", " ", sd.get_text(" ", strip=True))
    print("Testo (primi 1500 caratteri):\n" + testo_pagina[:1500])
    print(f"\nHTML salvato in {CARTELLA}/ (1_home, 2_elenco, 3_dettaglio)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
