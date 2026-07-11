"""Calcolo delle medie pesate e dei trend per partito.

Eseguito ogni notte dallo scheduler (vedi scheduler/jobs.py).
Il peso di ogni sondaggio combina tre fattori:

    peso = peso_recency(giorni) * peso_campione(n) * affidabilita_istituto

- peso_recency: decadimento esponenziale (non a gradini) in funzione
  dei giorni trascorsi dalla data di rilevazione. Un decadimento
  continuo evita discontinuità artificiali attorno alle soglie
  7/30/60/90 giorni menzionate nel documento requisiti.
- peso_campione: satura oltre una soglia (es. 1500) per non premiare
  in modo lineare campioni enormi rispetto a quelli standard.
- affidabilita_istituto: normalizzata 0-1, ricalcolata settimanalmente
  dal servizio reliability.py confrontando le previsioni storiche
  dell'istituto con i risultati elettorali reali.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

# Costante di decadimento: peso ~= 0.5 dopo 30 giorni.
# ln(2) / 30 -> half-life di 30 giorni, tarabile.
HALF_LIFE_GIORNI = 30.0
_LAMBDA = math.log(2) / HALF_LIFE_GIORNI

CAMPIONE_SATURAZIONE = 1500


def peso_recency(data_rilevazione: date, oggi: date | None = None) -> float:
    oggi = oggi or date.today()
    giorni = max((oggi - data_rilevazione).days, 0)
    return math.exp(-_LAMBDA * giorni)


def peso_campione(campione: int | None) -> float:
    if not campione or campione <= 0:
        return 0.5  # penalizza ma non azzera i sondaggi senza campione dichiarato
    return min(campione / CAMPIONE_SATURAZIONE, 1.0)


def peso_sondaggio(
    data_rilevazione: date,
    campione: int | None,
    affidabilita_istituto: float,
    oggi: date | None = None,
) -> float:
    """Peso complessivo normalizzato indicativamente in [0, 1]."""
    return (
        peso_recency(data_rilevazione, oggi)
        * peso_campione(campione)
        * max(min(affidabilita_istituto, 1.0), 0.0)
    )


@dataclass
class PuntoSondaggio:
    data_rilevazione: date
    percentuale: float
    campione: int | None
    affidabilita_istituto: float


def media_pesata(punti: list[PuntoSondaggio], oggi: date | None = None) -> float | None:
    if not punti:
        return None
    pesi = [
        peso_sondaggio(p.data_rilevazione, p.campione, p.affidabilita_istituto, oggi)
        for p in punti
    ]
    somma_pesi = sum(pesi)
    if somma_pesi == 0:
        return None
    return sum(p.percentuale * w for p, w in zip(punti, pesi)) / somma_pesi


def trend(punti: list[PuntoSondaggio], giorni: int, oggi: date | None = None) -> float | None:
    """Variazione della media pesata tra oggi e (oggi - giorni)."""
    oggi = oggi or date.today()
    soglia = oggi - timedelta(days=giorni)

    punti_attuali = [p for p in punti if p.data_rilevazione <= oggi]
    punti_passati = [p for p in punti if p.data_rilevazione <= soglia]

    media_attuale = media_pesata(punti_attuali, oggi)
    media_passata = media_pesata(punti_passati, soglia)

    if media_attuale is None or media_passata is None:
        return None
    return round(media_attuale - media_passata, 2)


def calcola_aggregato_giornaliero(
    punti: list[PuntoSondaggio], oggi: date | None = None
) -> dict:
    """Restituisce il dict da persistere in `aggregate` per un partito/giorno."""
    oggi = oggi or date.today()
    media_semplice = (
        round(sum(p.percentuale for p in punti) / len(punti), 2) if punti else None
    )
    return {
        "data": oggi,
        "media": media_semplice,
        "media_pesata": (
            round(m, 2) if (m := media_pesata(punti, oggi)) is not None else None
        ),
        "trend7": trend(punti, 7, oggi),
        "trend30": trend(punti, 30, oggi),
        "trend90": trend(punti, 90, oggi),
        "n_sondaggi": len(punti),
    }
