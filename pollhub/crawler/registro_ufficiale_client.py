"""Client del registro ufficiale dei sondaggi (sondaggipoliticoelettorali.it).

Il sito e' un'applicazione ASP.NET con sessione: serve la home per il
cookie, poi ogni "clic" e' un POST dello stesso form con il nome (e il
valore) del pulsante submit premuto. Verificato dal cPanel il 5/12/2026:
home -> elenco (13 sondaggi per pagina, dal piu' recente) -> dettaglio
(`GestioneSondaggio.aspx`, solo metadati) -> pulsante "Scarica Sondaggio"
(PDF con le percentuali nei blocchi "Domanda:/Risposta:").

Il modulo non scrive nel database e non interpreta le percentuali (vedi
registro_ufficiale_parser.py). Richiede pause tra le richieste: il sito
e' pubblico ma e' una risorsa pubblica da non sovraccaricare.
"""

from __future__ import annotations

import io
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.sondaggipoliticoelettorali.it"
UA = "PollyticoBot/0.1 (+https://pollytico.it)"
TIMEOUT = 25
PAUSA_SECONDI = 1.5
TENTATIVI = 3

BOTTONE_PAGINA_SUCCESSIVA = ("ctl00$Contenuto$dgSondaggi_PaginaSuccessiva", " > ")

_RE_DATA = re.compile(r"_Row\d+_DataInserimento$")
_RE_REALIZZATORE = re.compile(r"_Row\d+_Realizzatore$")
_RE_COMMITTENTE = re.compile(r"_Row\d+_Committente$")
_RE_PAGINAZIONE = re.compile(r"Pagina (\d+) di (\d+) \((\d+) elementi\)")


class RegistroError(RuntimeError):
    """Il registro non risponde come previsto (sessione scaduta, struttura cambiata, ...)."""


@dataclass
class RigaElenco:
    data_inserimento: date
    realizzatore: str
    committente: str | None
    titolo: str | None
    bottone: tuple[str, str]  # (name, value) del submit che apre il dettaglio


@dataclass
class Dettaglio:
    meta: dict[str, str]
    html: str
    pdf: bytes | None = None
    risposta: requests.Response | None = field(default=None, repr=False)


def _parse_data(testo: str) -> date | None:
    try:
        return datetime.strptime((testo or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def righe_da_html(html: str) -> list[RigaElenco]:
    """Sondaggi dell'elenco corrente (una pagina)."""
    soup = BeautifulSoup(html, "html.parser")
    righe: list[RigaElenco] = []
    for tr in soup.select("table tr"):
        data = tr.find("input", attrs={"name": _RE_DATA})
        if data is None:
            continue
        giorno = _parse_data(data.get("value", ""))
        if giorno is None:
            continue
        real = tr.find("input", attrs={"name": _RE_REALIZZATORE})
        comm = tr.find("input", attrs={"name": _RE_COMMITTENTE})
        celle = tr.find_all("td")
        righe.append(
            RigaElenco(
                data_inserimento=giorno,
                realizzatore=(real.get("value") if real else "") or "",
                committente=(comm.get("value") if comm else None) or None,
                titolo=celle[-1].get_text(" ", strip=True) if celle else None,
                bottone=(data["name"], data.get("value", "")),
            )
        )
    return righe


def paginazione_da_html(html: str) -> tuple[int, int, int] | None:
    """(pagina corrente, pagine totali, elementi totali), se presente."""
    m = _RE_PAGINAZIONE.search(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


# Etichette del dettaglio -> chiave. Ordine significativo: le prime
# corrispondenze vincono ("... realizzato il sondaggio - Da/A" prima di
# "Soggetto che ha realizzato il sondaggio").
_CHIAVI_META = [
    ("data_da", r"periodo in cui .* realizzato il sondaggio\s*-\s*da\b"),
    ("data_a", r"periodo in cui .* realizzato il sondaggio\s*-\s*a\b"),
    ("titolo", r"^titolo"),
    ("realizzatore", r"che ha realizzato il sondaggio"),
    ("committente", r"committente"),
    ("acquirente", r"acquirente"),
    ("mezzo", r"^mezzo"),
    ("data_pubblicazione", r"data di pubblicazione"),
    ("popolazione", r"popolazione"),
    ("estensione", r"estensione territoriale"),
    ("campionamento", r"metodo di campionamento"),
    ("campione", r"consistenza numerica"),
    ("margine_errore", r"rappresentativit"),
    ("raccolta", r"metodo raccolta"),
]


def meta_da_html(html: str) -> dict[str, str]:
    """Metadati della pagina di dettaglio: ogni cella contiene
    l'etichetta (<span>, una lunga frase di legge) seguita dal valore
    (<p>); le due celle di una riga sono campi diversi."""
    soup = BeautifulSoup(html, "html.parser")
    meta: dict[str, str] = {}
    for cella in soup.find_all("td"):
        span = cella.find("span", recursive=False)
        p = cella.find("p", recursive=False)
        if span is None or p is None:
            continue
        etichetta = re.sub(r"\s+", " ", span.get_text(" ", strip=True)).lower()
        valore = re.sub(r"\s+", " ", p.get_text(" ", strip=True))
        for chiave, pattern in _CHIAVI_META:
            if re.search(pattern, etichetta):
                meta.setdefault(chiave, valore)
                break
    return meta


def e_nazionale(estensione: str | None) -> bool:
    """True se l'estensione territoriale dichiarata e' tutta l'Italia
    ("Nazionale (totale Italia)", "totale Italia"); False per regioni,
    comuni, province, citta'."""
    t = (estensione or "").lower()
    if re.search(r"region|comun|provinc|citt|regionale|locale", t):
        return False
    return bool(re.search(r"nazional|italia", t))


def testo_da_pdf(pdf: bytes) -> str:
    from pypdf import PdfReader  # import locale: dipendenza usata solo da questo client

    lettore = PdfReader(io.BytesIO(pdf))
    return "\n".join((p.extract_text() or "") for p in lettore.pages)


class RegistroClient:
    def __init__(self, base_url: str = BASE_URL, pausa: float = PAUSA_SECONDI, sessione: requests.Session | None = None):
        self.base_url = base_url.rstrip("/")
        self.pausa = pausa
        self.s = sessione or requests.Session()
        self.s.headers["User-Agent"] = UA
        self._ultima_richiesta = 0.0

    # -- rete --------------------------------------------------------
    def _attendi(self) -> None:
        trascorso = time.monotonic() - self._ultima_richiesta
        if trascorso < self.pausa:
            time.sleep(self.pausa - trascorso)

    def _richiesta(self, metodo: str, url: str, **kwargs) -> requests.Response:
        ultimo: Exception | None = None
        for tentativo in range(1, TENTATIVI + 1):
            self._attendi()
            try:
                resp = self.s.request(metodo, url, timeout=TIMEOUT, **kwargs)
                self._ultima_richiesta = time.monotonic()
                if resp.status_code >= 500:
                    raise RegistroError(f"HTTP {resp.status_code} da {url}")
                if "sessionended" in resp.url:
                    raise RegistroError("sessione scaduta")
                return resp
            except (requests.RequestException, RegistroError) as exc:
                ultimo = exc
                self._ultima_richiesta = time.monotonic()
                if tentativo < TENTATIVI:
                    time.sleep(2 * tentativo)
        raise RegistroError(f"{metodo} {url} fallita dopo {TENTATIVI} tentativi: {ultimo!r}")

    @staticmethod
    def _campi_form(soup: BeautifulSoup) -> dict[str, str]:
        dati: dict[str, str] = {}
        for campo in soup.select("form input[name]"):
            if campo.get("type") in {"submit", "button", "image", "checkbox", "radio"}:
                continue
            dati[campo["name"]] = campo.get("value", "")
        for sel in soup.select("form select[name]"):
            scelta = sel.find("option", selected=True) or sel.find("option")
            dati[sel["name"]] = scelta.get("value", "") if scelta else ""
        return dati

    def _premi(self, risposta: requests.Response, bottone: tuple[str, str]) -> requests.Response:
        soup = BeautifulSoup(risposta.text, "html.parser")
        dati = self._campi_form(soup)
        dati[bottone[0]] = bottone[1]
        form = soup.find("form")
        azione = urljoin(risposta.url, form.get("action", "") if form else "")
        return self._richiesta("POST", azione, data=dati)

    # -- API ---------------------------------------------------------
    def apri_elenco(self) -> requests.Response:
        """Home (cookie) + prima pagina dell'elenco, dal piu' recente."""
        self._richiesta("GET", f"{self.base_url}/Home.aspx?st=HOME")
        resp = self._richiesta("GET", f"{self.base_url}/ListaSondaggi.aspx?st=SONDAGGI")
        if not righe_da_html(resp.text):
            raise RegistroError("elenco senza sondaggi: struttura cambiata?")
        return resp

    def pagina_successiva(self, pagina: requests.Response) -> requests.Response:
        return self._premi(pagina, BOTTONE_PAGINA_SUCCESSIVA)

    def elenca(self, dal: date | None = None, pagine_max: int = 5):
        """Genera (riga, pagina_html_response) dal piu' recente, fermandosi
        alla prima riga piu' vecchia di `dal` o dopo `pagine_max` pagine.
        Serve la response della pagina per poter aprire il dettaglio."""
        pagina = self.apri_elenco()
        for _ in range(pagine_max):
            for riga in righe_da_html(pagina.text):
                if dal is not None and riga.data_inserimento < dal:
                    return
                yield riga, pagina
            info = paginazione_da_html(pagina.text)
            if info is None or info[0] >= info[1]:
                return
            pagina = self.pagina_successiva(pagina)

    def dettaglio(self, riga: RigaElenco, pagina: requests.Response, scarica_pdf: bool = True) -> Dettaglio:
        det = self._premi(pagina, riga.bottone)
        if "GestioneSondaggio" not in det.url:
            raise RegistroError(f"dettaglio inatteso: {det.url}")
        risultato = Dettaglio(meta=meta_da_html(det.text), html=det.text, risposta=det)
        if scarica_pdf:
            risultato.pdf = self._scarica(det)
        return risultato

    def _scarica(self, det: requests.Response) -> bytes | None:
        soup = BeautifulSoup(det.text, "html.parser")
        el = (
            soup.find(attrs={"value": re.compile(r"scarica", re.I)})
            or soup.find(attrs={"title": re.compile(r"scarica", re.I)})
            or soup.find("a", string=re.compile(r"scarica", re.I))
        )
        if el is None:
            return None
        if el.name == "input" and el.get("name"):
            resp = self._premi(det, (el["name"], el.get("value", "")))
        elif el.get("href"):
            resp = self._richiesta("GET", urljoin(det.url, el["href"]))
        else:
            return None
        if not resp.content.startswith(b"%PDF"):
            raise RegistroError(f"allegato non e' un PDF ({resp.headers.get('Content-Type')})")
        return resp.content
