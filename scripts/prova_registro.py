#!/usr/bin/env python3
"""Prova di fattibilità (usa e getta): il cPanel riesce a leggere il
registro ufficiale dei sondaggi con `requests`?

NON scrive nel database. Passi, con pause tra le richieste:
  1. home (cookie di sessione ASP.NET);
  2. elenco dei sondaggi: legge le righe (data inserimento, realizzatore,
     committente, titolo);
  3. dettaglio del primo sondaggio: "preme" il pulsante della riga
     (submit ASP.NET) rispedendo il form con nome+valore del pulsante;
  4. pagina successiva dell'elenco, con lo stesso meccanismo.
Salva l'HTML di ogni passo in ~/registro_prova/ e stampa un riepilogo.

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

_RE_DATA = re.compile(r"_Row\d+_DataInserimento$")
_RE_REALIZZATORE = re.compile(r"_Row\d+_Realizzatore$")
_RE_COMMITTENTE = re.compile(r"_Row\d+_Committente$")


def salva(nome: str, resp: requests.Response) -> None:
    CARTELLA.mkdir(parents=True, exist_ok=True)
    (CARTELLA / nome).write_text(resp.text, encoding="utf-8")


def riepilogo_risposta(titolo: str, resp: requests.Response) -> None:
    print(f"\n=== {titolo} ===")
    print(f"URL finale : {resp.url}")
    print(f"Stato HTTP : {resp.status_code}  | byte: {len(resp.content)}  | tempo: {resp.elapsed.total_seconds():.1f}s")
    if resp.history:
        print("Redirect   : " + " -> ".join(f"{r.status_code} {r.headers.get('Location', '?')}" for r in resp.history))
    if "sessionended" in resp.url:
        print("ATTENZIONE: rimandato a 'sessione scaduta'.")


def campi_form(soup: BeautifulSoup) -> dict[str, str]:
    """Campi del form ASP.NET (ViewState incluso) da rispedire a ogni
    postback; i pulsanti submit NON vanno inclusi (si aggiunge solo
    quello 'premuto')."""
    dati: dict[str, str] = {}
    for campo in soup.select("form input[name]"):
        if campo.get("type") in {"submit", "button", "image", "checkbox", "radio"}:
            continue
        dati[campo["name"]] = campo.get("value", "")
    for sel in soup.select("form select[name]"):
        scelta = sel.find("option", selected=True) or sel.find("option")
        dati[sel["name"]] = scelta.get("value", "") if scelta else ""
    return dati


def righe_elenco(soup: BeautifulSoup) -> list[dict]:
    """Una voce per sondaggio nell'elenco corrente."""
    righe = []
    for tr in soup.select("table tr"):
        data = tr.find("input", attrs={"name": _RE_DATA})
        if data is None:
            continue
        real = tr.find("input", attrs={"name": _RE_REALIZZATORE})
        comm = tr.find("input", attrs={"name": _RE_COMMITTENTE})
        celle = tr.find_all("td")
        righe.append(
            {
                "data": data.get("value", ""),
                "realizzatore": real.get("value") if real else None,
                "committente": comm.get("value") if comm else None,
                "titolo": celle[-1].get_text(" ", strip=True) if celle else None,
                "bottone": (data["name"], data.get("value", "")),
            }
        )
    return righe


def premi(s: requests.Session, risposta: requests.Response, bottone: tuple[str, str]) -> requests.Response:
    """Simula il clic su un pulsante submit ASP.NET della pagina `risposta`."""
    soup = BeautifulSoup(risposta.text, "html.parser")
    dati = campi_form(soup)
    dati[bottone[0]] = bottone[1]
    form = soup.find("form")
    azione = urljoin(risposta.url, form.get("action", "") if form else "")
    return s.post(azione, data=dati, timeout=TIMEOUT)


def stampa_righe(righe: list[dict], quante: int = 5) -> None:
    for r in righe[:quante]:
        print(f"  {r['data']} | {r['realizzatore']} | {r['committente']} | {r['titolo']}")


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
    righe = righe_elenco(soup)
    m = re.search(r"Pagina \d+ di \d+ \(\d+ elementi\)", soup.get_text(" ", strip=True))
    print(f"Paginazione: {m.group(0) if m else 'non trovata'} | righe lette in questa pagina: {len(righe)}")
    stampa_righe(righe, 13)
    if not righe:
        print("Nessuna riga letta: guarda ~/registro_prova/2_elenco.html")
        return 1
    time.sleep(PAUSA)

    try:
        det = premi(s, elenco, righe[0]["bottone"])
    except requests.RequestException as exc:
        print(f"FALLITO al passo 3 (dettaglio): {exc!r}")
        return 1
    salva("3_dettaglio.html", det)
    riepilogo_risposta(f"3. Dettaglio di: {righe[0]['data']} | {righe[0]['realizzatore']} | {righe[0]['titolo']}", det)
    sd = BeautifulSoup(det.text, "html.parser")
    for i, tabella in enumerate(sd.find_all("table")[:8]):
        print(f"Tabella {i}: id={tabella.get('id')!r} righe={len(tabella.find_all('tr'))}")
    testo = re.sub(r"\s+", " ", sd.get_text(" ", strip=True))
    print("Testo (primi 2500 caratteri):\n" + testo[:2500])
    time.sleep(PAUSA)

    try:
        succ = premi(s, elenco, ("ctl00$Contenuto$dgSondaggi_PaginaSuccessiva", " > "))
    except requests.RequestException as exc:
        print(f"FALLITO al passo 4 (pagina successiva): {exc!r}")
        return 1
    salva("4_pagina2.html", succ)
    riepilogo_risposta("4. Pagina successiva dell'elenco", succ)
    s2 = BeautifulSoup(succ.text, "html.parser")
    m2 = re.search(r"Pagina \d+ di \d+ \(\d+ elementi\)", s2.get_text(" ", strip=True))
    print(f"Paginazione: {m2.group(0) if m2 else 'non trovata'}")
    stampa_righe(righe_elenco(s2), 3)

    print(f"\nHTML salvato in {CARTELLA}/ (1_home, 2_elenco, 3_dettaglio, 4_pagina2)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
