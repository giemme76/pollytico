"""Test per pollhub/services/dashboard_data.py, in particolare per il
refactor di questa sessione: il selettore 30/90/180gg deve ricalcolare
DAVVERO la media pesata sulla finestra selezionata (prima leggeva
sempre lo stesso Aggregate.media_pesata calcolato su tutta la storia,
e il selettore non cambiava alcun numero), e il confronto "vs periodo
precedente" deve scalare con l'ampiezza della finestra invece di
restare sempre ancorato a un offset fisso di 30gg."""

from __future__ import annotations

from datetime import date, timedelta

from pollhub.models.aggregate import Aggregate
from pollhub.services.dashboard_data import GIORNI_RANGE_DEFAULT, carica_dashboard
from tests.conftest import crea_sondaggio

OGGI = date(2026, 7, 19)


def _popola_serie_crescente(db_session, pollster, partito, giorni_totali=200, passo=5):
    """Sondaggi distribuiti negli ultimi `giorni_totali` giorni, con un
    trend chiaramente crescente (valori più vecchi più bassi): serve a
    poter distinguere in modo inequivocabile una finestra corta da una
    lunga (medie diverse) e un delta positivo da uno negativo."""
    for i in range(0, giorni_totali, passo):
        d = OGGI - timedelta(days=i)
        valore = 40.0 + (giorni_totali - i) * 0.02
        crea_sondaggio(db_session, pollster, partito, d, valore)
        # L'aggregato giornaliero alimenta SOLO il grafico "Andamento"
        # (rimasto sul vecchio sistema per scelta esplicita), non le
        # card in alto: qui basta un valore qualsiasi non-NULL perché
        # `ultima_data` (letta da Aggregate) esista.
        db_session.add(Aggregate(party_id=partito.id, data=d, media_pesata=valore))
    db_session.commit()


class TestNessunDato:
    def test_senza_sondaggi_restituisce_stato_vuoto(self, db_session):
        dati = carica_dashboard(db_session, giorni_range=GIORNI_RANGE_DEFAULT)
        assert dati.ha_dati is False
        assert dati.ultimo_aggiornamento == "—"
        assert dati.ultimo_sondaggio == "—"
        assert dati.coalizioni == []


class TestRangeNonValido:
    def test_range_non_valido_ricade_sul_default(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        dati = carica_dashboard(db_session, giorni_range=999)
        assert dati.giorni_range == GIORNI_RANGE_DEFAULT


class TestSelettoreRangeCambiaINumeri:
    """Il cuore del refactor di questa sessione: prima di questo fix,
    cambiare il selettore 30/90/180gg non spostava di un decimale i
    valori delle card (bug segnalato esplicitamente dall'utente)."""

    def test_finestre_diverse_danno_medie_diverse(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        valore_30 = carica_dashboard(db_session, giorni_range=30).coalizioni[0].valore
        valore_90 = carica_dashboard(db_session, giorni_range=90).coalizioni[0].valore
        valore_180 = carica_dashboard(db_session, giorni_range=180).coalizioni[0].valore
        assert len({valore_30, valore_90, valore_180}) == 3

    def test_finestra_corta_riflette_solo_i_dati_piu_recenti_e_alti(self, db_session, fixture_base):
        # Trend crescente = i dati più vecchi hanno percentuali più
        # basse: una finestra di 30gg (solo i dati più recenti, più
        # alti) deve dare una media maggiore di una finestra di 180gg
        # (che include anche i dati vecchi, più bassi).
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        valore_30 = float(carica_dashboard(db_session, giorni_range=30).coalizioni[0].valore)
        valore_180 = float(carica_dashboard(db_session, giorni_range=180).coalizioni[0].valore)
        assert valore_30 > valore_180

    def test_numero_sondaggi_riflette_la_finestra_selezionata(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        n_30 = carica_dashboard(db_session, giorni_range=30).numero_sondaggi
        n_180 = carica_dashboard(db_session, giorni_range=180).numero_sondaggi
        assert n_30 < n_180


class TestConfrontoPeriodoPrecedente:
    """Il fix di oggi: il confronto deve usare una finestra precedente
    della STESSA ampiezza di quella selezionata (adiacente, non
    sovrapposta), non più un offset fisso di 30gg — altrimenti a
    90/180gg le due finestre si sovrappongono quasi del tutto e il
    delta diventa poco informativo."""

    def test_trend_crescente_da_delta_positivo_su_ogni_range(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        for giorni in (30, 90, 180):
            riga = carica_dashboard(db_session, giorni_range=giorni).coalizioni[0]
            assert riga.delta_etichetta.startswith("▲"), (
                f"a {giorni}gg atteso delta positivo, trovato {riga.delta_etichetta!r}"
            )

    def test_delta_scala_con_lampiezza_della_finestra(self, db_session, fixture_base):
        # Con un trend lineare crescente, un confronto su un periodo più
        # lungo (180gg vs 180gg precedenti) deve accumulare una
        # variazione maggiore di uno su un periodo corto (30gg vs 30gg
        # precedenti): verifica che l'ampiezza della finestra di
        # confronto segua davvero giorni_range e non sia rimasta fissa.
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])

        def _delta_numerico(etichetta: str) -> float:
            # "▲ 1.3 vs periodo prec." -> 1.3
            return float(etichetta.split()[1])

        delta_30 = _delta_numerico(carica_dashboard(db_session, giorni_range=30).coalizioni[0].delta_etichetta)
        delta_180 = _delta_numerico(carica_dashboard(db_session, giorni_range=180).coalizioni[0].delta_etichetta)
        assert delta_180 > delta_30

    def test_serie_piatta_da_stabile(self, db_session, fixture_base):
        # Nessun trend: stesso valore per tutti i sondaggi, il delta
        # deve risultare "stabile", non un falso positivo/negativo per
        # rumore in virgola mobile.
        for i in range(0, 200, 5):
            d = OGGI - timedelta(days=i)
            crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], d, 30.0)
            db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=d, media_pesata=30.0))
        db_session.commit()
        riga = carica_dashboard(db_session, giorni_range=30).coalizioni[0]
        assert riga.delta_etichetta == "— stabile"

    def test_nessun_dato_nel_periodo_precedente_da_non_disponibile(self, db_session, fixture_base):
        # Solo sondaggi recenti, nessuno storico abbastanza vecchio da
        # popolare la finestra di confronto: il delta deve essere "n/d",
        # non 0 o un errore.
        for i in range(0, 10, 2):
            d = OGGI - timedelta(days=i)
            crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], d, 30.0)
            db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=d, media_pesata=30.0))
        db_session.commit()
        riga = carica_dashboard(db_session, giorni_range=30).coalizioni[0]
        assert "n/d" in riga.delta_etichetta


class TestUltimoSondaggioVsUltimoAggiornamento:
    """Distinzione richiesta esplicitamente dall'utente: 'ultimo
    aggiornamento' è la data dell'ultimo ricalcolo (Aggregate), 'ultimo
    sondaggio' è la data del Poll più recente davvero raccolto — le due
    possono differire (il job gira anche senza nuovi sondaggi)."""

    def test_le_due_date_possono_differire(self, db_session, fixture_base):
        # Aggregate più recente di 2 giorni rispetto all'ultimo Poll
        # raccolto (simula il job notturno che gira senza nuovi dati).
        crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], OGGI - timedelta(days=2), 30.0)
        db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=OGGI, media_pesata=30.0))
        db_session.commit()

        dati = carica_dashboard(db_session, giorni_range=30)
        assert dati.ultimo_aggiornamento == "19 Luglio 2026"
        assert dati.ultimo_sondaggio == "17 Luglio 2026"
        assert dati.ultimo_aggiornamento != dati.ultimo_sondaggio
