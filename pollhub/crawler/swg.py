"""Crawler per SWG.

SWG non pubblica un archivio proprio facilmente scrapabile (il sito
istituzionale pubblica solo report PDF "Radar" periodici, non tabelle
di intenzione di voto). I dati settimanali di SWG vengono però raccolti
in forma tabellare dalla community su Wikipedia, che è la fonte più
stabile e strutturata disponibile pubblicamente. Vedi
`wikipedia_source.py` per il parser condiviso tra tutti gli istituti
che compaiono in quella pagina.
"""

from __future__ import annotations

from .base import BasePollCrawler, RawPollRecord
from .wikipedia_source import estrai_sondaggi_istituto, fetch_html


class SwgCrawler(BasePollCrawler):
    slug = "swg"

    #: varianti con cui Wikipedia riporta il nome dell'istituto
    nomi_istituto = ["swg"]

    def fetch(self) -> list[RawPollRecord]:
        html = fetch_html()
        return estrai_sondaggi_istituto(html, self.slug, self.nomi_istituto)
