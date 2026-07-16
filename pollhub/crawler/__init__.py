"""Registro dei crawler disponibili, usato dallo scheduler per
istanziare il crawler corretto in base a pollsters.slug."""

from .base import BasePollCrawler
from .demopolis import DemopolisCrawler
from .emg import EmgCrawler
from .euromedia import EuromediaCrawler
from .ipsos import IpsosCrawler
from .noto import NotoCrawler
from .quorum import QuorumCrawler
from .swg import SwgCrawler
from .tecne import TecneCrawler
from .youtrend import YouTrendCrawler
from .youtrend_supermedia import YouTrendSupermediaCrawler

REGISTRO_CRAWLER: dict[str, type[BasePollCrawler]] = {
    c.slug: c
    for c in [
        SwgCrawler,
        TecneCrawler,
        IpsosCrawler,
        EmgCrawler,
        EuromediaCrawler,
        QuorumCrawler,
        DemopolisCrawler,
        NotoCrawler,
        YouTrendCrawler,
        YouTrendSupermediaCrawler,
    ]
}
