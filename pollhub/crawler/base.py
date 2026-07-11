"""Interfaccia comune per tutti i crawler degli istituti di sondaggi.

Ogni crawler concreto (swg.py, ipsos.py, tecne.py, ...) implementa
`BasePollCrawler` e restituisce una lista di `RawPollRecord`. La
normalizzazione (mapping alias -> sigla partito) NON avviene qui:
il crawler si limita a restituire il dato così come lo trova sulla
fonte, incluso il payload grezzo per audit/debug.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class RawPartyResult:
    """Risultato per un singolo partito così come riportato dalla fonte,
    PRIMA della normalizzazione del nome partito."""

    nome_partito_raw: str
    percentuale: float


@dataclass
class RawPollRecord:
    """Un singolo sondaggio così come estratto dal crawler."""

    pollster_slug: str
    data_rilevazione: date
    data_pubblicazione: date
    committente: str | None
    campione: int | None
    metodo: str | None
    fonte: str
    url: str
    risultati: list[RawPartyResult]
    note: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


class BasePollCrawler(ABC):
    """Contratto che ogni crawler di istituto deve rispettare."""

    #: slug univoco, deve corrispondere a pollsters.slug nel DB
    slug: str

    @abstractmethod
    def fetch(self) -> list[RawPollRecord]:
        """Recupera i sondaggi pubblicati dalla fonte (scraping/API/RSS).

        Deve essere idempotente: chiamate ripetute su dati già noti
        devono restituire record equivalenti, così che il layer di
        import possa deduplicare su (pollster_slug, data_rilevazione,
        committente).
        """
        raise NotImplementedError

    def run(self) -> list[RawPollRecord]:
        """Punto di ingresso usato dallo scheduler. Wrappa `fetch()`
        con logging/gestione errori comune (da estendere)."""
        return self.fetch()
