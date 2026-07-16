"""Crawler per la Supermedia YouTrend/AGI.

Fonte diversa da tutte le altre: non è un sondaggio di un singolo
istituto, ma una media pesata settimanale che YouTrend calcola su più
sondaggi recenti di più istituti (Demopolis, EMG, Ipsos, SWG, Tecnè...),
pubblicata come articolo di blog su youtrend.it/category/supermedia/.

Perché serve un parser dedicato invece di riusare wikipedia_source.py:
i numeri NON sono in una tabella HTML ma scritti in prosa dentro il
corpo dell'articolo (es. "Fratelli d'Italia si conferma primo partito
[...] con il 27,6% delle intenzioni di voto"). Il grafico allegato a
ogni articolo è solo un'immagine (JPG), non estraibile senza OCR.

Strategia di estrazione, deliberatamente conservativa:
1. Isola SOLO i tag <p> dentro <article>, per non raccogliere per
   sbaglio testo di altre sezioni della pagina (box "Articoli
   collegati" con estratti di ALTRI articoli, che possono citare gli
   stessi partiti con percentuali diverse). Il testo alt delle immagini
   non viene mai letto per lo stesso motivo.
2. Per ogni partito noto, cerca la prima occorrenza del suo nome in
   prosa e la prima percentuale "NN,N%" (o "NN%") entro una finestra di
   caratteri subito dopo. Non usa il markup "grassetto": i redattori a
   volte mettono in grassetto anche altre frasi (es. il nome della
   Supermedia stessa), quindi non è un ancoraggio affidabile.
3. Se un articolo restituisce meno di 5 partiti riconosciuti, viene
   scartato per intero: è il segnale che il formato del testo è
   cambiato rispetto a quello osservato in fase di sviluppo (l'archivio
   copre più di un anno di articoli scritti da autori diversi) ed è
   più sicuro perdere quell'aggiornamento che importare dati parziali
   senza che nessuno se ne accorga.

Come per gli altri crawler, la normalizzazione nome-partito -> sigla
(party_aliases) avviene a valle, mai qui.
"""

from __future__ import annotations

import re
from datetime import date

import requests
from bs4 import BeautifulSoup, Tag

from .base import BasePollCrawler, RawPartyResult, RawPollRecord

_BASE_CATEGORIA = "https://www.youtrend.it/category/supermedia/"
_USER_AGENT = "PollHubItalia/0.1 (+https://github.com/pollhub)"

# Varianti testuali con cui la prosa degli articoli nomina ciascun
# partito. La prima variante di ogni gruppo è quella usata come
# `nome_partito_raw` nel record restituito (deve avere un alias
# corrispondente in party_aliases, vedi schema.sql).
_GRUPPI_PARTITO: list[list[str]] = [
    ["Fratelli d'Italia", "Fratelli d’Italia"],
    ["Partito Democratico"],
    ["Movimento 5 Stelle"],
    ["Forza Italia"],
    ["Alleanza Verdi Sinistra", "Alleanza Verdi e Sinistra"],
    ["Lega"],
    ["Futuro Nazionale"],
    ["Azione"],
    ["Italia Viva"],
    ["+Europa"],
    ["Noi Moderati"],
    ["Sud Chiama Nord", "Sud chiama Nord"],
    # Partiti minori che possono comparire in prosa ma non hanno (ancora)
    # una riga in `parties`: passano comunque a valle come
    # nome_partito_raw e vengono scartati lì da normalizza_partito
    # (UnknownPartyAliasError), loggati come "colonne ignorate", MAI
    # inventati qui.
    ["Partito Liberaldemocratico"],
]

# Numero minimo di partiti riconosciuti perché un articolo sia
# considerato attendibile (vedi docstring del modulo).
_SOGLIA_MINIMA_PARTITI = 5

_RE_URL_ARTICOLO = re.compile(r"/20\d{2}/\d{2}/\d{2}/")
_RE_PERCENTUALE = re.compile(r"(\d{1,2})(?:[,.](\d))?\s*%")

# Lettera unicode (non cifra, non underscore): usata per un confine di
# parola "manuale" al posto di \b, perché \b fallisce su nomi che
# iniziano con un carattere non alfabetico come "+Europa" (tra due
# caratteri non-\w, come uno spazio e un "+", \b non scatta). Senza
# questo confine, "Azione" combacerebbe anche dentro "rilevAZIONE",
# "ponderAZIONE", "variAZIONE" ecc. — parole italiane in "-azione" sono
# ovunque nella prosa di questi articoli.
_LETTERA = r"[^\W\d_]"


def _scarica(url: str) -> str:
    resp = requests.get(url, headers={"User-Agent": _USER_AGENT}, timeout=30)
    resp.raise_for_status()
    return resp.text


def _url_pagina_categoria(numero: int) -> str:
    return _BASE_CATEGORIA if numero <= 1 else f"{_BASE_CATEGORIA}page/{numero}/"


def _estrai_url_articoli_da_pagina(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls: list[str] = []
    for h2 in soup.find_all("h2"):
        a = h2.find("a", href=True)
        if a and _RE_URL_ARTICOLO.search(a["href"]):
            urls.append(a["href"])
    return urls


def _data_da_url(url: str) -> date | None:
    """Estrae la data dal path /YYYY/MM/DD/ dell'URL, senza dover
    scaricare l'articolo: permette di decidere se fermare la paginazione
    guardando solo l'elenco, molto più economico."""
    m = _RE_URL_ARTICOLO.search(url)
    if m is None:
        return None
    try:
        return date.fromisoformat(m.group(0).strip("/"))
    except ValueError:
        return None


def elenca_tutti_url_articoli(
    max_pagine: int = 100, piu_recente_di: date | None = None
) -> list[str]:
    """Percorre l'archivio della categoria Supermedia (usato solo dallo
    script di backfill una tantum, mai dal crawler schedulato normale:
    vedi `YouTrendSupermediaCrawler.PAGINE_DA_CONTROLLARE`).

    L'archivio risale a molto prima di quanto serva (la Supermedia esce
    da anni, ben oltre la finestra di 400 giorni che la dashboard
    considera): con `piu_recente_di` la paginazione si ferma non appena
    incontra un articolo più vecchio di quella data, invece di scaricare
    centinaia di pagine inutili. Il listato è in ordine cronologico
    decrescente (più recenti prima), quindi appena si supera la soglia
    è sicuro fermarsi del tutto."""
    urls: list[str] = []
    for numero_pagina in range(1, max_pagine + 1):
        try:
            html = _scarica(_url_pagina_categoria(numero_pagina))
        except requests.exceptions.HTTPError as exc:
            # WordPress restituisce 404 (non una pagina vuota con 200)
            # una volta superata l'ultima pagina dell'archivio: è la
            # normale condizione di fine paginazione, non un errore.
            status = exc.response.status_code if exc.response is not None else None
            if status == 404:
                break
            raise
        trovati = _estrai_url_articoli_da_pagina(html)
        if not trovati:
            break

        raggiunta_soglia = False
        for url in trovati:
            if piu_recente_di is not None:
                data_articolo = _data_da_url(url)
                if data_articolo is not None and data_articolo < piu_recente_di:
                    raggiunta_soglia = True
                    break
            urls.append(url)
        if raggiunta_soglia:
            break
    return urls


_RE_FINE_FRASE = re.compile(r"[.!?]")


def _percentuale_da_match(m: re.Match) -> float:
    parte_intera, decimale = m.group(1), m.group(2)
    return float(parte_intera) + (float(decimale) / 10 if decimale else 0.0)


def _cerca_percentuale_in_avanti_stessa_frase(testo: str, nome_variante: str) -> float | None:
    """Cerca, per OGNI occorrenza del nome (non solo la prima), una
    percentuale nella stessa frase, senza mai superare il terminatore
    (. ! ?) successivo. Fondamentale: un nome può comparire di sfuggita
    in una frase che non parla affatto del suo dato (es. "...dopo
    l'uscita dalla Lega." — qui non c'è nessuna percentuale prima del
    punto), e la vera percentuale sta in una frase successiva. Cercare
    senza rispettare i confini di frase farebbe "sconfinare" la ricerca
    fino al numero sbagliato, di un partito diverso."""
    pattern = re.compile(rf"(?<!{_LETTERA}){re.escape(nome_variante)}(?!{_LETTERA})", re.IGNORECASE)
    pos = 0
    while True:
        m = pattern.search(testo, pos)
        if m is None:
            return None
        m_fine = _RE_FINE_FRASE.search(testo, m.end())
        fine_frase = m_fine.start() if m_fine else len(testo)
        m_pct = _RE_PERCENTUALE.search(testo[m.end():fine_frase])
        if m_pct is not None:
            return _percentuale_da_match(m_pct)
        pos = m.end()  # questa occorrenza non ha un dato associato, prova la successiva


def _cerca_percentuale_prima_del_nome(testo: str, nome_variante: str) -> float | None:
    """Copre il costrutto opposto, tipico degli "esordi" di un nuovo
    partito: "...l'esordio al 2,9% di Futuro Nazionale". Qui la
    percentuale precede il nome. Pattern volutamente stretto (la "%"
    dev'essere seguita subito da "di" e poi dal nome, senza altro testo
    in mezzo) per non reintrodurre lo stesso rischio di falsi positivi
    a distanza che ha causato il bug su "Lega"."""
    pattern = re.compile(
        r"(\d{1,2})(?:[,.](\d))?\s*%\s+di\s+" + re.escape(nome_variante) + rf"(?!{_LETTERA})",
        re.IGNORECASE,
    )
    m = pattern.search(testo)
    return _percentuale_da_match(m) if m is not None else None


def _estrai_percentuali_da_testo(testo: str) -> list[RawPartyResult]:
    risultati: list[RawPartyResult] = []
    for varianti in _GRUPPI_PARTITO:
        valore: float | None = None
        for nome in varianti:
            valore = _cerca_percentuale_in_avanti_stessa_frase(testo, nome)
            if valore is not None:
                break
        if valore is None:
            for nome in varianti:
                valore = _cerca_percentuale_prima_del_nome(testo, nome)
                if valore is not None:
                    break
        if valore is not None and 0 < valore <= 60:
            risultati.append(RawPartyResult(nome_partito_raw=varianti[0], percentuale=valore))
    return risultati


def _testo_paragrafi_articolo(soup: BeautifulSoup) -> str:
    contenitore: Tag = soup.find("article") or soup
    paragrafi = contenitore.find_all("p")
    return " ".join(p.get_text(" ", strip=True) for p in paragrafi)


def _estrai_record_da_html(html: str, url: str, pollster_slug: str) -> RawPollRecord | None:
    soup = BeautifulSoup(html, "html.parser")

    meta_data = soup.find("meta", attrs={"property": "article:published_time"})
    contenuto_meta = meta_data.get("content") if meta_data else None
    if not contenuto_meta:
        return None
    try:
        data_pubblicazione = date.fromisoformat(contenuto_meta[:10])
    except ValueError:
        return None

    testo = _testo_paragrafi_articolo(soup)
    risultati = _estrai_percentuali_da_testo(testo)
    if len(risultati) < _SOGLIA_MINIMA_PARTITI:
        return None

    return RawPollRecord(
        pollster_slug=pollster_slug,
        # Non esiste una "data di rilevazione" del campione, come per un
        # sondaggio singolo: la Supermedia è una ponderazione di più
        # sondaggi delle 1-2 settimane precedenti. Usiamo la data di
        # pubblicazione dell'articolo per entrambi i campi, coerente con
        # la definizione "ultimo giorno utile per considerare questo
        # dato come istantanea del quadro politico".
        data_rilevazione=data_pubblicazione,
        data_pubblicazione=data_pubblicazione,
        committente=None,
        campione=None,
        metodo="Media pesata di più istituti (Supermedia YouTrend/AGI)",
        fonte="YouTrend/AGI - La Supermedia",
        url=url,
        risultati=risultati,
        note=(
            "Non è il sondaggio di un singolo istituto ma una media pesata "
            "settimanale calcolata da YouTrend/AGI su più sondaggi recenti."
        ),
        raw_payload={"testo_estratto": testo[:3000]},
    )


def estrai_record_da_url(url: str, pollster_slug: str) -> RawPollRecord | None:
    html = _scarica(url)
    return _estrai_record_da_html(html, url, pollster_slug)


class YouTrendSupermediaCrawler(BasePollCrawler):
    slug = "youtrend_supermedia"

    #: quante pagine dell'archivio (10 articoli ciascuna) controllare ad
    #: ogni esecuzione schedulata normale. La Supermedia esce circa una
    #: volta a settimana, quindi la prima pagina è ampiamente
    #: sufficiente: il dedup a valle su (pollster, data_rilevazione)
    #: rende comunque innocuo un valore più alto, che però appesantirebbe
    #: ogni esecuzione senza motivo. Il backfill storico completo vive
    #: invece in scripts/seed_youtrend_supermedia.py.
    PAGINE_DA_CONTROLLARE = 1

    def fetch(self) -> list[RawPollRecord]:
        record: list[RawPollRecord] = []
        for numero_pagina in range(1, self.PAGINE_DA_CONTROLLARE + 1):
            html_lista = _scarica(_url_pagina_categoria(numero_pagina))
            for url in _estrai_url_articoli_da_pagina(html_lista):
                r = estrai_record_da_url(url, self.slug)
                if r is not None:
                    record.append(r)
        return record
