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
from pollhub.models.party import Coalition, Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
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
        # L'aggregato giornaliero alimenta SOLO la data di
        # "ultimo aggiornamento", non le card in alto né la torta: qui basta un valore qualsiasi non-NULL perché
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


def _aggiungi_lista_indipendente(db_session, pollster, nome, sigla, colore, valore, giorni_totali=60, passo=5):
    """Crea un partito senza coalizione (es. Azione) con uno storico di
    sondaggi: usato per verificare che _top_forze_politiche unisca
    correttamente coalizioni e liste indipendenti nello stesso
    ordinamento (comportamento aggiunto per la 'quarta forza
    politica' nelle card di riepilogo)."""
    partito = Party(nome=nome, sigla=sigla, colore=colore, attivo=True, coalizione=None)
    db_session.add(partito)
    db_session.commit()
    for i in range(0, giorni_totali, passo):
        d = OGGI - timedelta(days=i)
        crea_sondaggio(db_session, pollster, partito, d, valore)
    return partito


class TestForzePrincipali:
    """Card di riepilogo in cima alla home: devono includere anche la
    prima lista indipendente per valore (es. Azione), non solo le
    coalizioni attive — a differenza di `dati.coalizioni`, che resta
    solo-coalizioni perché alimenta 'Coalizioni e liste principali'."""

    def test_lista_indipendente_entra_tra_le_prime_4(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        _aggiungi_lista_indipendente(
            db_session, fixture_base["pollster"], "Azione", "AZ", "#00a3e0", valore=3.5
        )
        dati = carica_dashboard(db_session, giorni_range=30)
        nomi = [c.nome for c in dati.forze_principali]
        assert "Azione" in nomi

    def test_ordinate_per_valore_decrescente(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        _aggiungi_lista_indipendente(
            db_session, fixture_base["pollster"], "Azione", "AZ", "#00a3e0", valore=3.5
        )
        dati = carica_dashboard(db_session, giorni_range=30)
        valori = [float(c.valore) for c in dati.forze_principali]
        assert valori == sorted(valori, reverse=True)

    def test_limitate_a_top_n(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        for i, (nome, sigla) in enumerate([("Azione", "AZ"), ("Italia Viva", "IV"), ("Futuro Nazionale", "FN")]):
            _aggiungi_lista_indipendente(
                db_session, fixture_base["pollster"], nome, sigla, "#888888", valore=3.0 + i
            )
        dati = carica_dashboard(db_session, giorni_range=30)
        assert len(dati.forze_principali) == 4

    def test_coalizioni_restano_invariate_da_questa_modifica(self, db_session, fixture_base):
        # dati.coalizioni deve continuare a contenere SOLO le coalizioni
        # attive (usata da 'Coalizioni e liste principali'), anche con liste
        # indipendenti presenti nel DB.
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        _aggiungi_lista_indipendente(
            db_session, fixture_base["pollster"], "Azione", "AZ", "#00a3e0", valore=3.5
        )
        dati = carica_dashboard(db_session, giorni_range=30)
        nomi_coalizioni = [c.nome for c in dati.coalizioni]
        assert "Azione" not in nomi_coalizioni


class TestIndecisiAffluenza:
    """Box 'Indecisi' e 'Affluenza probabile' in home: popolati
    dall'ultima rilevazione (per data) che riporta questi due campi,
    per ora solo sondaggi Demopolis (vedi
    crawler/registro_nazionale_sondaggi.py)."""

    def test_nessun_dato_i_campi_restano_none(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        dati = carica_dashboard(db_session, giorni_range=30)
        assert dati.indecisi is None
        assert dati.affluenza is None
        assert dati.data_indecisi_affluenza is None

    def test_ultima_rilevazione_popola_i_campi(self, db_session, fixture_base):
        _popola_serie_crescente(db_session, fixture_base["pollster"], fixture_base["partito"])
        demopolis = Pollster(nome="Demopolis", slug="demopolis", affidabilita=88.0)
        db_session.add(demopolis)
        db_session.commit()
        poll_vecchio = Poll(
            pollster=demopolis, data_rilevazione=date(2026, 4, 10), data_pubblicazione=date(2026, 4, 10),
            stato="attivo", campione=1000, indecisi=18.0, affluenza=62.0,
        )
        poll_recente = Poll(
            pollster=demopolis, data_rilevazione=date(2026, 6, 30), data_pubblicazione=date(2026, 6, 30),
            stato="attivo", campione=1000, indecisi=17.0, affluenza=66.0,
        )
        db_session.add_all([poll_vecchio, poll_recente])
        db_session.flush()
        db_session.add(PollResult(poll_id=poll_recente.id, party_id=fixture_base["partito"].id, percentuale=30.0))
        db_session.commit()

        dati = carica_dashboard(db_session, giorni_range=30)
        # Deve prendere la rilevazione più recente (30/06), non la più vecchia (10/04).
        assert dati.indecisi == "17"
        assert dati.affluenza == "66"
        assert dati.data_indecisi_affluenza == "30 Giugno 2026"


class TestTortaPrimiPartiti:
    """Torta in home: i primi 8 partiti (singoli, non coalizioni) del
    periodo selezionato, piu' una fetta "Altri" che completa il 100%."""

    def _popola(self, db_session, fixture_base, valori):
        # Il primo valore va al partito in coalizione della fixture:
        # senza almeno una coalizione la home resta allo stato vuoto.
        crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], OGGI, valori[0])
        for i, valore in enumerate(valori[1:], start=1):
            _aggiungi_lista_indipendente(
                db_session, fixture_base["pollster"], f"Lista {i}", f"L{i}", "#123456", valore=valore
            )
        db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=OGGI, media_pesata=1.0))
        db_session.commit()

    def test_primi_quattro_ordinati_piu_altri(self, db_session, fixture_base):
        self._popola(db_session, fixture_base, [5.0, 30.0, 12.0, 25.0, 8.0, 4.0])
        # 6 partiti in tutto: tutti dentro, "Altri" è il resto fino a 100
        fette = carica_dashboard(db_session, giorni_range=30).torta
        assert [(f.nome, f.valore) for f in fette] == [
            ("Lista 1", "30.0"), ("Lista 3", "25.0"), ("Lista 2", "12.0"),
            ("Lista 4", "8.0"), ("Fratelli d'Italia", "5.0"), ("Lista 5", "4.0"),
            ("Altri", "16.0"),
        ]
        assert all(f.d.startswith("M") for f in fette)

    def test_senza_resto_niente_fetta_altri(self, db_session, fixture_base):
        self._popola(db_session, fixture_base, [40.0, 30.0, 20.0, 10.0])
        fette = carica_dashboard(db_session, giorni_range=30).torta
        assert [f.nome for f in fette] == ["Fratelli d'Italia", "Lista 1", "Lista 2", "Lista 3"]

    def test_al_massimo_otto_partiti(self, db_session, fixture_base):
        self._popola(db_session, fixture_base, [10.0] + [9.0 - i for i in range(9)])
        fette = carica_dashboard(db_session, giorni_range=30).torta
        assert len(fette) == 9 and fette[-1].nome == "Altri"
        assert fette[-2].nome == "Lista 7"

    def test_un_solo_partito_al_cento_per_cento_resta_disegnabile(self, db_session, fixture_base):
        self._popola(db_session, fixture_base, [100.0])
        (fetta,) = carica_dashboard(db_session, giorni_range=30).torta
        assert fetta.d.count("A") == 2  # un arco da 360 gradi in SVG non si vede
