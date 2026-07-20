"""Query dedicate alla dashboard Home (sez. 7 del documento requisiti):
media nazionale per coalizione, andamento storico, composizione,
affidabilità istituti, ultimi sondaggi. Separate dalle route web per
essere testabili senza dover passare da Jinja2/FastAPI.

Il layout di riferimento è quello di "Pollytico Dashboard.dc.html"
(mockup fornito dall'utente): la dashboard ragiona a livello di
COALIZIONE (non di singolo partito) sia per le card di riepilogo sia
per il grafico di andamento, con il dettaglio per singolo sondaggio
mostrato solo nella lista "Ultimi sondaggi". Il grafico è un SVG
disegnato a mano (non Chart.js): la matematica delle coordinate è
la stessa del mockup, replicata qui lato Python invece che in JS,
perché il rendering è server-side (Jinja2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from pollhub.models.aggregate import Aggregate
from pollhub.models.party import Coalition, Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from pollhub.services.aggregation import PuntoSondaggio, media_pesata
from pollhub.services.formatting import etichetta_breve_coalizione as _etichetta_breve_coalizione
from pollhub.services.formatting import formatta_data_breve as _formatta_data_breve
from pollhub.services.formatting import formatta_data_estesa as _formatta_data_estesa
from pollhub.services.trend_helpers import bucket_affidabilita as _bucket_affidabilita
from pollhub.services.trend_helpers import COLORE_MUTO, COLORE_NEGATIVO, COLORE_POSITIVO

# Finestre temporali selezionabili dal toggle "30gg / 90gg / 180gg".
GIORNI_RANGE_VALIDI = (30, 90, 180)
GIORNI_RANGE_DEFAULT = 180

# Colori del toggle range e dei badge affidabilità: allineati 1:1 al
# mockup, non arbitrari.
_COLORE_RANGE_ATTIVO_SFONDO = "#1a1a1a"
_COLORE_RANGE_ATTIVO_TESTO = "#f6f4ef"
_COLORE_RANGE_INATTIVO = "#6b6a63"
# Coordinate dell'area del grafico SVG: identiche al mockup
# (viewBox 0 0 480 300, area utile chartX0..chartX1 / chartY0..chartY1).
_CHART_X0, _CHART_X1 = 0.0, 400.0
_CHART_Y0, _CHART_Y1 = 16.0, 260.0
_PUNTI_GRAFICO_MAX = 13  # come nel mockup: 13 punti campionati su 180gg


@dataclass
class VoceRange:
    giorni: int
    etichetta: str
    sfondo: str
    colore: str


@dataclass
class CoalizioneRiepilogo:
    nome: str
    colore: str
    valore: str  # già formattato "46.8", per stampa diretta nel template
    delta_etichetta: str
    delta_colore: str


@dataclass
class PercorsoCoalizione:
    """Solo la geometria della linea: nome/valore di ciascuna coalizione
    sono mostrati in una legenda HTML sopra il grafico (vedi
    home.html), non come testo dentro l'SVG. In precedenza il nome e il
    valore venivano scritti come <text> accanto all'ultimo punto della
    linea, posizionati con coordinate calcolate a mano: tre bug diversi
    (etichette sovrapposte tra loro con valori vicini, l'etichetta più a
    sinistra dell'asse X tagliata dal bordo del viewBox, ed etichette
    che finivano fuori posto per via dello scarto tra la scala del
    viewBox SVG e la larghezza CSS effettiva su mobile — quest'ultimo
    mai completamente diagnosticabile senza ispezionare il DOM live)
    hanno reso quell'approccio troppo fragile. Una legenda HTML normale
    non ha nessuno di questi problemi: il browser la dispone da solo."""

    nome: str
    colore: str
    d: str
    ultimo_x: str
    ultimo_y: str


@dataclass
class LineaGriglia:
    y: str
    etichetta_y: str
    etichetta: str


@dataclass
class EtichettaX:
    pos: str
    etichetta: str
    ancora: str = "middle"


@dataclass
class RigaPartito:
    sigla: str
    valore: str
    colore: str


@dataclass
class RigaComposizione:
    nome: str
    valore: str
    colore: str
    partiti: list[RigaPartito] = field(default_factory=list)


@dataclass
class RigaAffidabilita:
    nome: str
    etichetta: str
    sfondo: str
    colore: str


@dataclass
class ValoreSondaggio:
    etichetta: str
    valore: str


@dataclass
class SondaggioCard:
    istituto: str
    data: str
    committente: str
    righe: list[ValoreSondaggio] = field(default_factory=list)


@dataclass
class DatiDashboard:
    ha_dati: bool
    ultimo_aggiornamento: str
    # Data dell'ultimo sondaggio effettivamente raccolto (Poll.data_rilevazione
    # più recente): diversa da ultimo_aggiornamento, che è la data
    # dell'ultimo ricalcolo dell'aggregato (gira ogni notte anche senza
    # nuovi sondaggi, quindi può essere più recente della raccolta vera).
    ultimo_sondaggio: str
    numero_sondaggi: int
    giorni_range: int
    range_opzioni: list[VoceRange] = field(default_factory=list)
    coalizioni: list[CoalizioneRiepilogo] = field(default_factory=list)
    # Le card di riepilogo in cima alla home: non solo le coalizioni
    # attive, ma le prime 4 forze politiche in assoluto (coalizioni +
    # liste indipendenti come Azione, Italia Viva, Futuro Nazionale,
    # unite nello stesso ordinamento) — a differenza di `coalizioni`,
    # che resta "solo coalizioni" perché serve anche alla legenda/colori
    # del grafico Andamento, volutamente non toccato in questo cambio.
    forze_principali: list[CoalizioneRiepilogo] = field(default_factory=list)
    percorsi: list[PercorsoCoalizione] = field(default_factory=list)
    linee_griglia: list[LineaGriglia] = field(default_factory=list)
    etichette_x: list[EtichettaX] = field(default_factory=list)
    # True quando ci sono coalizioni con un valore attuale (le card in
    # alto restano popolate) ma meno di _PUNTI_MINIMI_PER_LINEA giorni di
    # storico nella finestra selezionata: il grafico "Andamento" mostra
    # un messaggio invece di pallini isolati senza alcuna linea.
    andamento_insufficiente: bool = False
    composizione: list[RigaComposizione] = field(default_factory=list)
    affidabilita: list[RigaAffidabilita] = field(default_factory=list)
    sondaggi: list[SondaggioCard] = field(default_factory=list)
    # Ultima rilevazione di indecisi/affluenza dichiarata da un istituto
    # (per ora solo Demopolis, vedi crawler/registro_nazionale_sondaggi.py):
    # None quando nessun sondaggio importato la riporta ancora.
    indecisi: str | None = None
    affluenza: str | None = None
    data_indecisi_affluenza: str | None = None


def _opzioni_range(giorni_range: int) -> list[VoceRange]:
    return [
        VoceRange(
            giorni=g,
            etichetta=f"{g}gg",
            sfondo=_COLORE_RANGE_ATTIVO_SFONDO if g == giorni_range else "transparent",
            colore=_COLORE_RANGE_ATTIVO_TESTO if g == giorni_range else _COLORE_RANGE_INATTIVO,
        )
        for g in GIORNI_RANGE_VALIDI
    ]


def _punti_per_partito_finestra(
    db: Session, fine: date, giorni: int
) -> dict[int, list[PuntoSondaggio]]:
    """Tutti i sondaggi attivi (per party_id) con data_rilevazione in
    [fine - giorni, fine]: la base dati grezza su cui ricalcolare una
    media pesata "vera" per la finestra selezionata (30/90/180gg),
    invece di leggere da `aggregate` un unico valore già calcolato su
    TUTTA la storia con decadimento continuo (che rendeva il selettore
    30/90/180gg ininfluente sui numeri delle card — cambiava solo il
    grafico "Andamento" e il conteggio sondaggi)."""
    inizio = fine - timedelta(days=giorni)
    righe = (
        db.query(
            PollResult.party_id,
            PollResult.percentuale,
            Poll.data_rilevazione,
            Poll.campione,
            Pollster.affidabilita,
        )
        .join(Poll, PollResult.poll_id == Poll.id)
        .join(Pollster, Poll.pollster_id == Pollster.id)
        .filter(Poll.stato == "attivo")
        .filter(Poll.data_rilevazione >= inizio)
        .filter(Poll.data_rilevazione <= fine)
        .all()
    )
    punti: dict[int, list[PuntoSondaggio]] = {}
    for party_id, percentuale, data_rilevazione, campione, affidabilita in righe:
        punti.setdefault(party_id, []).append(
            PuntoSondaggio(
                data_rilevazione=data_rilevazione,
                percentuale=float(percentuale),
                campione=campione,
                affidabilita_istituto=(
                    float(affidabilita) / 100 if affidabilita is not None else 1.0
                ),
            )
        )
    return punti


def _valori_partiti_finestra(db: Session, fine: date, giorni: int) -> dict[int, float]:
    """{party_id: media pesata}, ricalcolata dal vivo sui soli sondaggi
    della finestra (vedi _punti_per_partito_finestra) — sostituisce la
    lettura diretta di Aggregate.media_pesata per tutti gli usi
    "valore attuale" della dashboard (card coalizioni, composizione,
    liste indipendenti), che devono muoversi col selettore 30/90/180gg."""
    punti_per_partito = _punti_per_partito_finestra(db, fine, giorni)
    valori: dict[int, float] = {}
    for party_id, punti in punti_per_partito.items():
        valore = media_pesata(punti, oggi=fine)
        if valore is not None:
            valori[party_id] = valore
    return valori


def _partiti_per_coalizione_finestra(
    db: Session, fine: date, giorni: int
) -> dict[str, list[RigaPartito]]:
    """Dettaglio dei singoli partiti dietro ciascuna riga di
    'Coalizioni e liste principali', ricalcolato sulla stessa finestra
    delle card in alto (stesso principio di `_valori_partiti_finestra`,
    ma senza sommare per coalizione, per mostrare il contributo di ogni
    partito)."""
    valori = _valori_partiti_finestra(db, fine, giorni)
    parties = (
        db.query(Party, Coalition)
        .join(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Party.attivo.is_(True))
        .filter(Coalition.attivo.is_(True))
        .all()
    )
    per_coalizione: dict[str, list[RigaPartito]] = {}
    for party, coalizione in parties:
        valore = valori.get(party.id)
        if valore is None:
            continue
        per_coalizione.setdefault(coalizione.nome, []).append(
            RigaPartito(
                sigla=party.sigla,
                valore=f"{valore:.1f}",
                colore=party.colore or coalizione.colore or "#888888",
            )
        )
    for lista in per_coalizione.values():
        lista.sort(key=lambda r: float(r.valore), reverse=True)
    return per_coalizione


def _liste_indipendenti_finestra(db: Session, fine: date, giorni: int) -> list[RigaComposizione]:
    """Partiti che non corrono in nessuna coalizione (es. Azione,
    Italia Viva, Futuro Nazionale: alleanze sciolte o mai formate per
    il 2026 — vedi la nota in schema.sql): in 'Coalizioni e liste
    principali' compaiono come riga singola alla pari di una
    coalizione, ricalcolata sulla stessa finestra selezionata."""
    valori = _valori_partiti_finestra(db, fine, giorni)
    parties = (
        db.query(Party, Coalition)
        .outerjoin(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Party.attivo.is_(True))
        .filter((Party.coalizione_id.is_(None)) | (Coalition.attivo.is_(False)))
        .all()
    )
    liste = []
    for party, _coalizione in parties:
        valore = valori.get(party.id)
        if valore is None:
            continue
        liste.append(RigaComposizione(nome=party.nome, valore=f"{valore:.1f}", colore=party.colore or "#888888"))
    return liste


def _totale_coalizioni_finestra(db: Session, fine: date, giorni: int) -> dict[str, float]:
    valori = _valori_partiti_finestra(db, fine, giorni)
    parties = (
        db.query(Party, Coalition)
        .join(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Party.attivo.is_(True))
        .filter(Coalition.attivo.is_(True))
        .all()
    )
    totali: dict[str, float] = {}
    for party, coalizione in parties:
        valore = valori.get(party.id)
        if valore is None:
            continue
        totali[coalizione.nome] = totali.get(coalizione.nome, 0.0) + valore
    return totali


def _delta_etichetta_colore_periodo(delta: float | None) -> tuple[str, str]:
    """Etichetta/colore per il confronto "periodo attuale vs periodo
    precedente di pari ampiezza" (vedi _coalizioni_riepilogo): a
    differenza di trend_helpers.delta_etichetta_colore (usato dalla
    pagina Partiti, che confronta sempre col dato di 30gg fa puntuale),
    qui l'ampiezza del confronto segue il selettore 30/90/180gg, quindi
    l'etichetta non può dire "vs 30gg" per non essere fuorviante quando
    il range selezionato è 90 o 180gg."""
    if delta is None:
        return "— n/d", COLORE_MUTO
    if delta > 0.05:
        return f"▲ {delta:.1f} vs periodo prec.", COLORE_POSITIVO
    if delta < -0.05:
        return f"▼ {abs(delta):.1f} vs periodo prec.", COLORE_NEGATIVO
    return "— stabile", COLORE_MUTO


def _coalizioni_riepilogo(db: Session, ultima_data: date, giorni_range: int) -> list[CoalizioneRiepilogo]:
    totali_oggi = _totale_coalizioni_finestra(db, ultima_data, giorni_range)
    # Il periodo di confronto è la finestra immediatamente precedente,
    # della STESSA ampiezza di quella selezionata (30/90/180gg): le due
    # finestre sono adiacenti e mai sovrapposte, cosi' il delta resta
    # significativo qualunque sia il range (prima era ancorato a un
    # offset fisso di 30gg, che a 90/180gg produceva finestre quasi
    # completamente sovrapposte e un delta poco informativo).
    totali_precedenti = _totale_coalizioni_finestra(
        db, ultima_data - timedelta(days=giorni_range), giorni_range
    )

    mappa_colore = {
        c.nome: c.colore for c in db.query(Coalition).filter(Coalition.attivo.is_(True)).all()
    }

    righe = []
    for nome, valore in sorted(totali_oggi.items(), key=lambda kv: kv[1], reverse=True):
        valore_precedente = totali_precedenti.get(nome)
        delta = (valore - valore_precedente) if valore_precedente is not None else None
        etichetta, colore_delta = _delta_etichetta_colore_periodo(delta)
        righe.append(
            CoalizioneRiepilogo(
                nome=nome,
                colore=mappa_colore.get(nome) or "#888888",
                valore=f"{valore:.1f}",
                delta_etichetta=etichetta,
                delta_colore=colore_delta,
            )
        )
    return righe


def _top_forze_politiche(
    db: Session, ultima_data: date, giorni_range: int, top_n: int = 4
) -> list[CoalizioneRiepilogo]:
    """Le prime `top_n` forze politiche in assoluto per le card di
    riepilogo in cima alla home: unisce coalizioni (sommate) e liste
    indipendenti (Azione, Italia Viva, Futuro Nazionale, ...) nello
    stesso ordinamento per valore, invece di mostrare solo le
    coalizioni attive come faceva `_coalizioni_riepilogo` — quella
    resta com'è perché usata anche per i colori/legenda del grafico
    Andamento, volutamente non toccato qui."""
    totali_oggi = _totale_coalizioni_finestra(db, ultima_data, giorni_range)
    totali_precedenti = _totale_coalizioni_finestra(
        db, ultima_data - timedelta(days=giorni_range), giorni_range
    )
    mappa_colore_coalizioni = {
        c.nome: c.colore for c in db.query(Coalition).filter(Coalition.attivo.is_(True)).all()
    }

    voci: list[tuple[str, float, float | None, str]] = [
        (nome, valore, totali_precedenti.get(nome), mappa_colore_coalizioni.get(nome) or "#888888")
        for nome, valore in totali_oggi.items()
    ]

    valori_oggi_partiti = _valori_partiti_finestra(db, ultima_data, giorni_range)
    valori_precedenti_partiti = _valori_partiti_finestra(
        db, ultima_data - timedelta(days=giorni_range), giorni_range
    )
    parties_indipendenti = (
        db.query(Party, Coalition)
        .outerjoin(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Party.attivo.is_(True))
        .filter((Party.coalizione_id.is_(None)) | (Coalition.attivo.is_(False)))
        .all()
    )
    for party, _coalizione in parties_indipendenti:
        valore = valori_oggi_partiti.get(party.id)
        if valore is None:
            continue
        voci.append((party.nome, valore, valori_precedenti_partiti.get(party.id), party.colore or "#888888"))

    voci.sort(key=lambda v: v[1], reverse=True)

    righe = []
    for nome, valore, valore_precedente, colore in voci[:top_n]:
        delta = (valore - valore_precedente) if valore_precedente is not None else None
        etichetta, colore_delta = _delta_etichetta_colore_periodo(delta)
        righe.append(
            CoalizioneRiepilogo(
                nome=nome,
                colore=colore,
                valore=f"{valore:.1f}",
                delta_etichetta=etichetta,
                delta_colore=colore_delta,
            )
        )
    return righe


def _ultimo_indecisi_affluenza(db: Session) -> tuple[float | None, float | None, date | None]:
    """L'ultima rilevazione (per data_rilevazione) che riporta indecisi
    e/o affluenza: per ora solo sondaggi Demopolis dal registro
    nazionale (vedi crawler/registro_nazionale_sondaggi.py), ma la
    query non è ristretta all'istituto per restare valida se in futuro
    altri istituti riporteranno questi dati."""
    riga = (
        db.query(Poll.indecisi, Poll.affluenza, Poll.data_rilevazione)
        .filter(Poll.stato == "attivo")
        .filter((Poll.indecisi.isnot(None)) | (Poll.affluenza.isnot(None)))
        .order_by(Poll.data_rilevazione.desc())
        .first()
    )
    if riga is None:
        return None, None, None
    indecisi, affluenza, data_rilevazione = riga
    return (
        float(indecisi) if indecisi is not None else None,
        float(affluenza) if affluenza is not None else None,
        data_rilevazione,
    )


def _serie_giornaliera_coalizioni(
    db: Session, ultima_data: date, giorni: int
) -> dict[str, list[tuple[date, float]]]:
    soglia = ultima_data - timedelta(days=giorni)
    righe = (
        db.query(Aggregate.data, Aggregate.media_pesata, Coalition.nome)
        .join(Party, Aggregate.party_id == Party.id)
        .join(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Aggregate.data >= soglia)
        .filter(Aggregate.data <= ultima_data)
        .filter(Party.attivo.is_(True))
        .filter(Coalition.attivo.is_(True))
        .order_by(Aggregate.data.asc())
        .all()
    )

    per_giorno: dict[date, dict[str, float]] = {}
    for data_riga, media_pesata, nome_coalizione in righe:
        if media_pesata is None:
            continue
        giorno = per_giorno.setdefault(data_riga, {})
        giorno[nome_coalizione] = giorno.get(nome_coalizione, 0.0) + float(media_pesata)

    nomi_coalizioni = sorted({nome for giorno in per_giorno.values() for nome in giorno})
    serie: dict[str, list[tuple[date, float]]] = {nome: [] for nome in nomi_coalizioni}
    for data_riga in sorted(per_giorno):
        for nome in nomi_coalizioni:
            if nome in per_giorno[data_riga]:
                serie[nome].append((data_riga, per_giorno[data_riga][nome]))
    return serie


def _sottocampiona(
    punti: list[tuple[date, float]], k: int = _PUNTI_GRAFICO_MAX
) -> list[tuple[date, float]]:
    """Riduce la serie a al massimo k punti equidistanti (primo e
    ultimo sempre inclusi), come i 13 punti su 180gg del mockup:
    con dati giornalieri il grafico sarebbe illeggibile."""
    n = len(punti)
    if n <= k:
        return punti
    indici = sorted({round(i * (n - 1) / (k - 1)) for i in range(k)})
    return [punti[i] for i in indici]


def _x_per_indice(i: int, n: int) -> float:
    if n <= 1:
        return _CHART_X0
    return _CHART_X0 + (i / (n - 1)) * (_CHART_X1 - _CHART_X0)


def _y_per_valore(v: float, y_max: float) -> float:
    return _CHART_Y1 - (v / y_max) * (_CHART_Y1 - _CHART_Y0)


def _costruisci_percorso(
    nome: str, colore: str, punti: list[tuple[date, float]], y_max: float
) -> PercorsoCoalizione:
    n = len(punti)
    coordinate = [(_x_per_indice(i, n), _y_per_valore(v, y_max)) for i, (_, v) in enumerate(punti)]
    d = " ".join(
        f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(coordinate)
    )
    ultimo_x, ultimo_y = coordinate[-1]
    return PercorsoCoalizione(
        nome=nome,
        colore=colore,
        d=d,
        ultimo_x=f"{ultimo_x:.1f}",
        ultimo_y=f"{ultimo_y:.1f}",
    )


def _linee_griglia(y_max: float) -> list[LineaGriglia]:
    valori = list(range(int(y_max), -1, -10))
    linee = []
    for v in valori:
        y = _y_per_valore(float(v), y_max)
        linee.append(LineaGriglia(y=f"{y:.1f}", etichetta_y=f"{y - 4:.1f}", etichetta=f"{v}%"))
    return linee


def _etichette_x(punti_campionati: list[tuple[date, float]], ultima_data: date) -> list[EtichettaX]:
    n = len(punti_campionati)
    if n == 0:
        return []
    if n == 1:
        indici = [0]
    else:
        indici = sorted({round(i * (n - 1) / 4) for i in range(5)})

    etichette = []
    for pos_indice, i in enumerate(indici):
        data_punto, _ = punti_campionati[i]
        x = _x_per_indice(i, n)
        giorni_fa = (ultima_data - data_punto).days
        etichetta = "oggi" if giorni_fa == 0 else f"{giorni_fa}gg"
        # L'etichetta più a sinistra è disegnata a x=0: con l'ancoraggio
        # "middle" di default, metà del testo finirebbe a x negativa e
        # verrebbe tagliata dal bordo del viewBox SVG (bug osservato in
        # produzione). Stesso discorso, specchiato, per quella più a
        # destra: la si ancora a "end" per tenerla ben dentro il margine
        # destro invece che a cavallo del bordo del viewBox.
        if pos_indice == 0:
            ancora = "start"
        elif pos_indice == len(indici) - 1:
            ancora = "end"
        else:
            ancora = "middle"
        etichette.append(EtichettaX(pos=f"{x:.1f}", etichetta=etichetta, ancora=ancora))
    return etichette


# Sotto questa soglia di giorni con un aggregato valido (media_pesata
# non NULL) non ha senso disegnare una "linea di andamento": con un
# solo punto il grafico mostrerebbe pallini isolati senza alcuna linea,
# che sembra un errore di rendering più che l'assenza di storico. Vedi
# `andamento_insufficiente` in DatiDashboard.
_PUNTI_MINIMI_PER_LINEA = 2


def _grafico_coalizioni(
    db: Session, ultima_data: date, giorni_range: int, mappa_colore: dict[str, str]
) -> tuple[list[PercorsoCoalizione], list[LineaGriglia], list[EtichettaX], bool]:
    serie = _serie_giornaliera_coalizioni(db, ultima_data, giorni_range)
    serie_campionata = {nome: _sottocampiona(punti) for nome, punti in serie.items() if punti}
    if not serie_campionata:
        return [], [], [], True

    punti_piu_lunghi = max(serie_campionata.values(), key=len)
    if len(punti_piu_lunghi) < _PUNTI_MINIMI_PER_LINEA:
        # Tipicamente: l'aggregazione gira da poco (o è girata solo a
        # mano finora) e in `aggregate` esiste ancora un solo giorno con
        # media_pesata non NULL nella finestra selezionata. Non è uno
        # stato di errore: si risolve da solo mano a mano che passano i
        # giorni e il job schedulato accumula uno storico continuo.
        return [], [], [], True

    valore_massimo = max(v for punti in serie_campionata.values() for _, v in punti)
    # Scala verticale dinamica (multipli di 10, con un margine del 15%
    # sopra il valore massimo osservato) invece del range fisso 0-52
    # del mockup, che era tarato sui dati di esempio.
    y_max = max(20.0, math.ceil((valore_massimo * 1.15) / 10.0) * 10.0)

    ordine = sorted(
        serie_campionata.items(), key=lambda kv: kv[1][-1][1], reverse=True
    )
    percorsi = [
        _costruisci_percorso(nome, mappa_colore.get(nome, "#888888"), punti, y_max)
        for nome, punti in ordine
    ]

    linee_griglia = _linee_griglia(y_max)
    etichette_x = _etichette_x(punti_piu_lunghi, ultima_data)

    return percorsi, linee_griglia, etichette_x, False


def _affidabilita_istituti(db: Session, limite: int = 5) -> list[RigaAffidabilita]:
    pollster_rows = (
        db.query(Pollster)
        .filter(Pollster.attivo.is_(True))
        .filter(Pollster.affidabilita.isnot(None))
        .order_by(Pollster.affidabilita.desc())
        .limit(limite)
        .all()
    )
    righe = []
    for p in pollster_rows:
        etichetta, sfondo, colore = _bucket_affidabilita(float(p.affidabilita))
        righe.append(RigaAffidabilita(nome=p.nome, etichetta=etichetta, sfondo=sfondo, colore=colore))
    return righe


def _sondaggi_recenti(db: Session, n: int = 6) -> list[SondaggioCard]:
    poll_rows = (
        db.query(Poll, Pollster)
        .join(Pollster, Poll.pollster_id == Pollster.id)
        .filter(Poll.stato == "attivo")
        .order_by(Poll.data_rilevazione.desc())
        .limit(n)
        .all()
    )
    if not poll_rows:
        return []

    poll_ids = [poll.id for poll, _ in poll_rows]
    risultati = (
        db.query(PollResult.poll_id, PollResult.percentuale, Coalition.nome, Coalition.sigla)
        .join(Party, PollResult.party_id == Party.id)
        .join(Coalition, Party.coalizione_id == Coalition.id)
        .filter(PollResult.poll_id.in_(poll_ids))
        .all()
    )

    totali_per_sondaggio: dict[int, dict[str, float]] = {}
    sigle_per_coalizione: dict[str, str | None] = {}
    for poll_id, percentuale, nome_coalizione, sigla_coalizione in risultati:
        totale = totali_per_sondaggio.setdefault(poll_id, {})
        totale[nome_coalizione] = totale.get(nome_coalizione, 0.0) + float(percentuale)
        sigle_per_coalizione[nome_coalizione] = sigla_coalizione

    schede = []
    for poll, pollster in poll_rows:
        totali = totali_per_sondaggio.get(poll.id, {})
        righe = [
            ValoreSondaggio(
                etichetta=_etichetta_breve_coalizione(nome, sigle_per_coalizione.get(nome)),
                valore=f"{valore:.1f}",
            )
            for nome, valore in sorted(totali.items(), key=lambda kv: kv[1], reverse=True)
        ]
        schede.append(
            SondaggioCard(
                istituto=pollster.nome,
                data=_formatta_data_breve(poll.data_rilevazione),
                committente=poll.committente or "—",
                righe=righe,
            )
        )
    return schede


def _ultima_data_sondaggio(db: Session) -> date | None:
    """Data dell'ultimo sondaggio attivo effettivamente raccolto,
    indipendentemente dal range selezionato (30/90/180gg): sempre il
    dato più recente in assoluto, non filtrato dalla finestra."""
    return db.query(func.max(Poll.data_rilevazione)).filter(Poll.stato == "attivo").scalar()


def _numero_sondaggi_nel_periodo(db: Session, ultima_data: date, giorni: int) -> int:
    soglia = ultima_data - timedelta(days=giorni)
    return (
        db.query(Poll)
        .filter(Poll.stato == "attivo")
        .filter(Poll.data_rilevazione >= soglia)
        .filter(Poll.data_rilevazione <= ultima_data)
        .count()
    )


def carica_dashboard(db: Session, giorni_range: int = GIORNI_RANGE_DEFAULT) -> DatiDashboard:
    """Costruisce tutti i dati per la home, nella forma già pronta per
    il template (stringhe formattate, path SVG calcolati): mantiene
    Jinja2 puramente di presentazione, senza logica o formattazione."""
    if giorni_range not in GIORNI_RANGE_VALIDI:
        giorni_range = GIORNI_RANGE_DEFAULT

    range_opzioni = _opzioni_range(giorni_range)

    ultima_data = db.query(func.max(Aggregate.data)).scalar()
    coalizioni = _coalizioni_riepilogo(db, ultima_data, giorni_range) if ultima_data is not None else []

    if ultima_data is None or not coalizioni:
        # Nessun aggregato ancora calcolato, oppure il job notturno gira
        # ma non ha ancora sondaggi da aggregare (riga presente in
        # `aggregate` con media_pesata NULL per ogni partito, es. cron
        # appena impostati o crawler che non trova ancora nulla): in
        # entrambi i casi la pagina deve mostrare lo stato vuoto invece
        # di sezioni a metà (card coalizioni assenti, grafico assente)
        # senza spiegazione.
        return DatiDashboard(
            ha_dati=False,
            ultimo_aggiornamento="—",
            ultimo_sondaggio="—",
            numero_sondaggi=0,
            giorni_range=giorni_range,
            range_opzioni=range_opzioni,
        )

    mappa_colore = {c.nome: c.colore for c in coalizioni}
    percorsi, linee_griglia, etichette_x, andamento_insufficiente = _grafico_coalizioni(
        db, ultima_data, giorni_range, mappa_colore
    )
    partiti_per_coalizione = _partiti_per_coalizione_finestra(db, ultima_data, giorni_range)
    composizione = [
        RigaComposizione(
            nome=c.nome,
            valore=c.valore,
            colore=c.colore,
            partiti=partiti_per_coalizione.get(c.nome, []),
        )
        for c in coalizioni
    ]
    # Le liste senza coalizione (Azione, Italia Viva, Futuro Nazionale)
    # entrano nella stessa classifica delle coalizioni, non in una
    # sezione separata: da qui il titolo "Coalizioni e liste
    # principali" invece di "Composizione coalizioni".
    composizione += _liste_indipendenti_finestra(db, ultima_data, giorni_range)
    composizione.sort(key=lambda r: float(r.valore), reverse=True)

    ultima_data_sondaggio = _ultima_data_sondaggio(db)
    forze_principali = _top_forze_politiche(db, ultima_data, giorni_range)

    indecisi_val, affluenza_val, data_indecisi_affluenza = _ultimo_indecisi_affluenza(db)

    return DatiDashboard(
        ha_dati=True,
        ultimo_aggiornamento=_formatta_data_estesa(ultima_data),
        ultimo_sondaggio=(
            _formatta_data_estesa(ultima_data_sondaggio) if ultima_data_sondaggio else "—"
        ),
        numero_sondaggi=_numero_sondaggi_nel_periodo(db, ultima_data, giorni_range),
        giorni_range=giorni_range,
        range_opzioni=range_opzioni,
        coalizioni=coalizioni,
        forze_principali=forze_principali,
        percorsi=percorsi,
        linee_griglia=linee_griglia,
        etichette_x=etichette_x,
        andamento_insufficiente=andamento_insufficiente,
        composizione=composizione,
        affidabilita=_affidabilita_istituti(db),
        sondaggi=_sondaggi_recenti(db),
        indecisi=(f"{indecisi_val:.0f}" if indecisi_val is not None else None),
        affluenza=(f"{affluenza_val:.0f}" if affluenza_val is not None else None),
        data_indecisi_affluenza=(
            _formatta_data_estesa(data_indecisi_affluenza) if data_indecisi_affluenza else None
        ),
    )
