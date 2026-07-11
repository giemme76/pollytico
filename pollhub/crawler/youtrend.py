"""Crawler per YouTrend.

Come per SWG, i dati di intenzione di voto di questo istituto vengono
raccolti in forma tabellare dalla community su Wikipedia (fonte più
stabile e strutturata rispetto a comunicati stampa/PDF sparsi). Vedi
wikipedia_source.py per il parser condiviso.
"""

from __future__ import annotations

from .base import BasePollCrawler, RawPollRecord
from .wikipedia_source import estrai_sondaggi_istituto, fetch_html


class YouTrendCrawler(BasePollCrawler):
    slug = "youtrend"

    #: varianti con cui Wikipedia riporta il nome dell'istituto
    nomi_istituto = ["youtrend", "you trend"]

    def fetch(self) -> list[RawPollRecord]:
        html = fetch_html()
        return estrai_sondaggi_istituto(html, self.slug, self.nomi_istituto)
