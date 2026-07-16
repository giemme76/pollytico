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

# Finestre temporali selezionabili dal toggle "30gg / 90gg / 180gg".
GIORNI_RANGE_VALIDI = (30, 90, 180)
GIORNI_RANGE_DEFAULT = 180

# Colori del toggle range e dei badge affidabilità: allineati 1:1 al
# mockup, non arbitrari.
_COLORE_RANGE_ATTIVO_SFONDO = "#1a1a1a"
_COLORE_RANGE_ATTIVO_TESTO = "#f6f4ef"
_COLORE_RANGE_INATTIVO = "#6b6a63"
_COLORE_MUTO = "#8a8880"
_COLORE_POSITIVO = "#1f7a4c"
_COLORE_NEGATIVO = "#a3402f"

_MESI_ABBREVIATI_IT = {
    1: "gen", 2: "feb", 3: "mar", 4: "apr", 5: "mag", 6: "giu",
    7: "lug", 8: "ago", 9: "set", 10: "ott", 11: "nov", 12: "dic",
}

# Coordinate dell'area del grafico SVG: identiche al mockup
# (viewBox 0 0 480 300, area utile chartX0..chartX1 / chartY0..chartY1).
_CHART_X0, _CHART_X1 = 0.0, 400.0
_CHART_Y0, _CHART_Y1 = 16.0, 260.0
_PUNTI_GRAFICO_MAX = 13  # come nel mockup: 13 punti campionati su 180gg

# Etichette brevi mostrate nelle card sondaggio (colonna CDX/CSX/M5S/TP):
# se una coalizione non è mappata qui si usa la sigla della coalizione
# stessa (o le prime 3 lettere del nome in maiuscolo) come fallback.
_ETICHETTE_BREVI_COALIZIONE = {
    "Centrodestra": "CDX",
    "Centrosinistra": "CSX",
    "Movimento 5 Stelle": "M5S",
    "Terzo Polo": "TP",
}


def _formatta_data_breve(d: date) -> str:
    return f"{d.day} {_MESI_ABBREVIATI_IT[d.month]}"


def _etichetta_breve_coalizione(nome: str, sigla: str | None) -> str:
    if nome in _ETICHETTE_BREVI_COALIZIONE:
        return _ETICHETTE_BREVI_COALIZIONE[nome]
    if sigla:
        return sigla
    return nome[:3].upper()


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
    nome: str
    colore: str
    d: str
    ultimo_x: str
    ultimo_y: str
    etichetta_x: str
    etichetta_y: str
    valore_y: str
    valore_etichetta: str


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
class RigaComposizione:
    nome: str
    valore: str
    colore: str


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
    numero_sondaggi: int
    giorni_range: int
    range_opzioni: list[VoceRange] = field(default_factory=list)
    coalizioni: list[CoalizioneRiepilogo] = field(default_factory=list)
    percorsi: list[PercorsoCoalizione] = field(default_factory=list)
    linee_griglia: list[LineaGriglia] = field(default_factory=list)
    etichette_x: list[EtichettaX] = field(default_factory=list)
    composizione: list[RigaComposizione] = field(default_factory=list)
    affidabilita: list[RigaAffidabilita] = field(default_factory=list)
    sondaggi: list[SondaggioCard] = field(default_factory=list)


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


def _totale_coalizioni_a_data(db: Session, data_riferimento: date) -> dict[str, float]:
    righe = (
        db.query(Aggregate.media_pesata, Coalition.nome)
        .join(Party, Aggregate.party_id == Party.id)
        .join(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Aggregate.data == data_riferimento)
        .filter(Party.attivo.is_(True))
        .filter(Coalition.attivo.is_(True))
        .all()
    )
    totali: dict[str, float] = {}
    for media_pesata, nome_coalizione in righe:
        if media_pesata is None:
            continue
        totali[nome_coalizione] = totali.get(nome_coalizione, 0.0) + float(media_pesata)
    return totali


def _data_piu_vicina(db: Session, target: date) -> date | None:
    """Ultima data <= target per cui esiste almeno un aggregato: la
    serie giornaliera può avere buchi (weekend, crawler fermo, ecc.),
    quindi il confronto "30gg fa" usa la data disponibile più vicina
    invece di assumere che esista un aggregato esatto per quel giorno."""
    riga = (
        db.query(Aggregate.data)
        .filter(Aggregate.data <= target)
        .order_by(Aggregate.data.desc())
        .first()
    )
    return riga[0] if riga else None


def _delta_etichetta_colore(delta: float | None) -> tuple[str, str]:
    if delta is None:
        return "— n/d", _COLORE_MUTO
    if delta > 0.05:
        return f"▲ {delta:.1f} vs 30gg", _COLORE_POSITIVO
    if delta < -0.05:
        return f"▼ {abs(delta):.1f} vs 30gg", _COLORE_NEGATIVO
    return "— stabile", _COLORE_MUTO


def _coalizioni_riepilogo(db: Session, ultima_data: date) -> list[CoalizioneRiepilogo]:
    totali_oggi = _totale_coalizioni_a_data(db, ultima_data)

    data_30 = _data_piu_vicina(db, ultima_data - timedelta(days=30))
    totali_30 = _totale_coalizioni_a_data(db, data_30) if data_30 else {}

    mappa_colore = {
        c.nome: c.colore for c in db.query(Coalition).filter(Coalition.attivo.is_(True)).all()
    }

    righe = []
    for nome, valore in sorted(totali_oggi.items(), key=lambda kv: kv[1], reverse=True):
        valore_30 = totali_30.get(nome)
        delta = (valore - valore_30) if valore_30 is not None else None
        etichetta, colore_delta = _delta_etichetta_colore(delta)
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
    nome: str, colore: str, punti: list[tuple[date, float]], y_max: float, label_y: float | None = None
) -> PercorsoCoalizione:
    """`label_y`, se indicato, sostituisce `ultimo_y` come riferimento
    verticale SOLO per le due righe di testo (nome + valore): il pallino
    e la linea restano sempre ancorati al vero valore, così un'eventuale
    correzione anti-sovrapposizione (vedi _disloca_etichette in
    _grafico_coalizioni) sposta solo l'etichetta, mai il dato."""
    n = len(punti)
    coordinate = [(_x_per_indice(i, n), _y_per_valore(v, y_max)) for i, (_, v) in enumerate(punti)]
    d = " ".join(
        f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(coordinate)
    )
    ultimo_x, ultimo_y = coordinate[-1]
    ultimo_valore = punti[-1][1]
    y_etichetta = ultimo_y if label_y is None else label_y
    return PercorsoCoalizione(
        nome=nome,
        colore=colore,
        d=d,
        ultimo_x=f"{ultimo_x:.1f}",
        ultimo_y=f"{ultimo_y:.1f}",
        etichetta_x=f"{ultimo_x + 10:.1f}",
        etichetta_y=f"{y_etichetta + 4:.1f}",
        valore_y=f"{y_etichetta + 18:.1f}",
        valore_etichetta=f"{ultimo_valore:.1f}%",
    )


# Distanza minima tra i punti di riferimento (ultimo_y) di due etichette
# consecutive. Ogni blocco di testo occupa dal proprio ancoraggio fino a
# +18 (base del valore) più l'altezza del carattere stesso: un margine
# troppo stretto qui (provato con 30: il blocco sotto restava a soli
# ~16px dalla riga sopra, ancora visivamente sovrapposto) lascia che il
# nome della coalizione sotto tocchi il valore di quella sopra. Trovato
# in produzione: con coalizioni vicine in valore (es. Movimento 5 Stelle
# 12.8% e Terzo Polo 5.5%, a meno di 30px l'una dall'altra sulla scala
# verticale) i nomi finivano scritti uno sopra l'altro e sopra le
# etichette della griglia (10%, 0%).
_DISTANZA_MINIMA_ETICHETTE = 38.0


def _disloca_etichette(coppie_ordinate: list[tuple[str, float]]) -> dict[str, float]:
    """`coppie_ordinate` è la lista (nome, ultimo_y) già ordinata dall'alto
    verso il basso (valore più alto = y più piccola = più in alto).
    Scorrendola in quest'ordine e spingendo in basso ogni etichetta
    troppo vicina alla precedente già sistemata, si ottiene una
    disposizione senza sovrapposizioni che preserva l'ordine verticale
    originale (l'etichetta più alta resta la più alta, ecc.)."""
    posizioni: dict[str, float] = {}
    y_precedente: float | None = None
    for nome, y in coppie_ordinate:
        y_finale = y if y_precedente is None else max(y, y_precedente + _DISTANZA_MINIMA_ETICHETTE)
        posizioni[nome] = y_finale
        y_precedente = y_finale
    return posizioni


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


def _grafico_coalizioni(
    db: Session, ultima_data: date, giorni_range: int, mappa_colore: dict[str, str]
) -> tuple[list[PercorsoCoalizione], list[LineaGriglia], list[EtichettaX]]:
    serie = _serie_giornaliera_coalizioni(db, ultima_data, giorni_range)
    serie_campionata = {nome: _sottocampiona(punti) for nome, punti in serie.items() if punti}
    if not serie_campionata:
        return [], [], []

    valore_massimo = max(v for punti in serie_campionata.values() for _, v in punti)
    # Scala verticale dinamica (multipli di 10, con un margine del 15%
    # sopra il valore massimo osservato) invece del range fisso 0-52
    # del mockup, che era tarato sui dati di esempio.
    y_max = max(20.0, math.ceil((valore_massimo * 1.15) / 10.0) * 10.0)

    ordine = sorted(
        serie_campionata.items(), key=lambda kv: kv[1][-1][1], reverse=True
    )
    # `ordine` è già dall'alto verso il basso (valore più alto = y più
    # piccola): calcoliamo prima la y "vera" di ciascuna etichetta, poi
    # la dislochiamo quanto basta per non farle sovrapporre quando due
    # coalizioni hanno valori ravvicinati (vedi _disloca_etichette).
    y_vera_per_nome = {
        nome: _y_per_valore(punti[-1][1], y_max) for nome, punti in ordine
    }
    y_etichetta_per_nome = _disloca_etichette(
        [(nome, y_vera_per_nome[nome]) for nome, _ in ordine]
    )
    percorsi = [
        _costruisci_percorso(
            nome, mappa_colore.get(nome, "#888888"), punti, y_max,
            label_y=y_etichetta_per_nome[nome],
        )
        for nome, punti in ordine
    ]

    linee_griglia = _linee_griglia(y_max)
    punti_piu_lunghi = max(serie_campionata.values(), key=len)
    etichette_x = _etichette_x(punti_piu_lunghi, ultima_data)

    return percorsi, linee_griglia, etichette_x


def _bucket_affidabilita(valore: float) -> tuple[str, str, str]:
    if valore >= 80:
        return "Alta", "rgba(31,122,76,0.12)", _COLORE_POSITIVO
    if valore >= 60:
        return "Media", "rgba(201,162,39,0.15)", "#8a6d13"
    return "Bassa", "rgba(176,57,47,0.12)", _COLORE_NEGATIVO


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
    coalizioni = _coalizioni_riepilogo(db, ultima_data) if ultima_data is not None else []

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
            numero_sondaggi=0,
            giorni_range=giorni_range,
            range_opzioni=range_opzioni,
        )

    mappa_colore = {c.nome: c.colore for c in coalizioni}
    percorsi, linee_griglia, etichette_x = _grafico_coalizioni(
        db, ultima_data, giorni_range, mappa_colore
    )
    composizione = [
        RigaComposizione(nome=c.nome, valore=c.valore, colore=c.colore) for c in coalizioni
    ]

    return DatiDashboard(
        ha_dati=True,
        ultimo_aggiornamento=_formatta_data_breve(ultima_data),
        numero_sondaggi=_numero_sondaggi_nel_periodo(db, ultima_data, giorni_range),
        giorni_range=giorni_range,
        range_opzioni=range_opzioni,
        coalizioni=coalizioni,
        percorsi=percorsi,
        linee_griglia=linee_griglia,
        etichette_x=etichette_x,
        composizione=composizione,
        affidabilita=_affidabilita_istituti(db),
        sondaggi=_sondaggi_recenti(db),
    )
