"""Helper di formattazione condivisi tra le pagine web (home, sondaggi,
partiti, istituti, ...). Estratti da `dashboard_data.py` quando la
pagina "Sondaggi" ne ha avuto bisogno anche lei, per non duplicare la
stessa tabella di mesi abbreviati e la stessa logica di etichetta breve
coalizione in due moduli diversi."""

from __future__ import annotations

from datetime import date

MESI_ABBREVIATI_IT = {
    1: "gen", 2: "feb", 3: "mar", 4: "apr", 5: "mag", 6: "giu",
    7: "lug", 8: "ago", 9: "set", 10: "ott", 11: "nov", 12: "dic",
}

# Etichette brevi mostrate nelle card sondaggio (colonna CDX/CSX/M5S/TP):
# se una coalizione non è mappata qui si usa la sigla della coalizione
# stessa (o le prime 3 lettere del nome in maiuscolo) come fallback.
_ETICHETTE_BREVI_COALIZIONE = {
    "Centrodestra": "CDX",
    "Centrosinistra": "CSX",
    "Movimento 5 Stelle": "M5S",
    "Terzo Polo": "TP",
}


def formatta_data_breve(d: date) -> str:
    return f"{d.day} {MESI_ABBREVIATI_IT[d.month]}"


def etichetta_breve_coalizione(nome: str, sigla: str | None) -> str:
    if nome in _ETICHETTE_BREVI_COALIZIONE:
        return _ETICHETTE_BREVI_COALIZIONE[nome]
    if sigla:
        return sigla
    return nome[:3].upper()


def formatta_intero_migliaia(n: int) -> str:
    """Formatta un intero con il punto come separatore delle migliaia
    (convenzione italiana), es. 1000 -> "1.000"."""
    return f"{n:,}".replace(",", ".")
