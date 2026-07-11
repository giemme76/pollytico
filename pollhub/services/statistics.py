"""Statistiche descrittive per la pagina partito/istituto
(media, minimo, massimo, distribuzione, ecc.).

TODO: implementare query aggregate su poll_results/polls filtrate per
partito o istituto e finestra temporale (default ultimi 24 mesi).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class StatistichePartito:
    media: float
    minimo: float
    massimo: float
    trend: float | None


def calcola_statistiche_partito(percentuali: list[float]) -> StatistichePartito | None:
    if not percentuali:
        return None
    return StatistichePartito(
        media=round(sum(percentuali) / len(percentuali), 2),
        minimo=min(percentuali),
        massimo=max(percentuali),
        trend=None,  # da collegare a aggregation.trend()
    )
