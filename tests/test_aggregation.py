"""Test per pollhub/services/aggregation.py: la media pesata è il
numero più importante di tutto il sito (è quello che finisce nelle
card della home), quindi qui si verificano sia le proprietà matematiche
di base sia i casi limite (lista vuota, campione mancante, tutti i pesi
a zero)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pollhub.services.aggregation import (
    CAMPIONE_SATURAZIONE,
    HALF_LIFE_GIORNI,
    PuntoSondaggio,
    calcola_aggregato_giornaliero,
    media_pesata,
    peso_campione,
    peso_recency,
    peso_sondaggio,
    trend,
)

OGGI = date(2026, 7, 19)


def _punto(giorni_fa: int, percentuale: float, campione: int | None = 1000, affidabilita: float = 1.0) -> PuntoSondaggio:
    return PuntoSondaggio(
        data_rilevazione=OGGI - timedelta(days=giorni_fa),
        percentuale=percentuale,
        campione=campione,
        affidabilita_istituto=affidabilita,
    )


class TestPesoRecency:
    def test_oggi_ha_peso_massimo(self):
        assert peso_recency(OGGI, oggi=OGGI) == pytest.approx(1.0)

    def test_decade_con_i_giorni(self):
        peso_recente = peso_recency(OGGI - timedelta(days=1), oggi=OGGI)
        peso_vecchio = peso_recency(OGGI - timedelta(days=60), oggi=OGGI)
        assert peso_recente > peso_vecchio

    def test_half_life_dimezza_il_peso(self):
        # Per definizione di half-life: dopo HALF_LIFE_GIORNI il peso
        # deve essere ~0.5 quello di oggi.
        peso = peso_recency(OGGI - timedelta(days=int(HALF_LIFE_GIORNI)), oggi=OGGI)
        assert peso == pytest.approx(0.5, abs=0.01)

    def test_data_futura_non_supera_il_peso_di_oggi(self):
        # Un sondaggio "nel futuro" rispetto a `oggi` non deve mai
        # pesare più di un sondaggio di oggi (giorni negativi clampati a 0).
        peso = peso_recency(OGGI + timedelta(days=5), oggi=OGGI)
        assert peso == pytest.approx(1.0)


class TestPesoCampione:
    def test_campione_alla_soglia_di_saturazione(self):
        assert peso_campione(CAMPIONE_SATURAZIONE) == pytest.approx(1.0)

    def test_campione_oltre_la_soglia_non_supera_1(self):
        assert peso_campione(CAMPIONE_SATURAZIONE * 10) == pytest.approx(1.0)

    def test_campione_meta_soglia(self):
        assert peso_campione(CAMPIONE_SATURAZIONE // 2) == pytest.approx(0.5)

    @pytest.mark.parametrize("campione", [None, 0, -100])
    def test_campione_mancante_o_invalido_penalizza_ma_non_azzera(self, campione):
        assert peso_campione(campione) == pytest.approx(0.5)


class TestMediaPesata:
    def test_lista_vuota_restituisce_none(self):
        assert media_pesata([]) is None

    def test_singolo_punto_restituisce_quel_valore(self):
        assert media_pesata([_punto(0, 30.0)], oggi=OGGI) == pytest.approx(30.0)

    def test_punto_piu_recente_pesa_di_piu(self):
        # Due sondaggi opposti in direzione: 20% (vecchio) e 40% (recente).
        # La media pesata deve stare più vicina al 40% recente che alla
        # media semplice (30%), proprio perché il decadimento dà più
        # peso ai dati freschi.
        punti = [_punto(90, 20.0), _punto(0, 40.0)]
        media = media_pesata(punti, oggi=OGGI)
        assert media > 30.0

    def test_stesso_peso_su_tutti_i_punti_da_media_semplice(self):
        # Stessa data e stesso campione per tutti i punti: la media
        # pesata deve collassare sulla media aritmetica.
        punti = [_punto(0, 10.0), _punto(0, 20.0), _punto(0, 30.0)]
        assert media_pesata(punti, oggi=OGGI) == pytest.approx(20.0)

    def test_affidabilita_zero_su_tutti_i_punti_restituisce_none(self):
        # Se tutti i pesi sono zero (affidabilità 0 per ogni sondaggio),
        # non si può dividere per somma_pesi=0: deve restituire None
        # invece di sollevare ZeroDivisionError.
        punti = [_punto(0, 30.0, affidabilita=0.0), _punto(5, 40.0, affidabilita=0.0)]
        assert media_pesata(punti, oggi=OGGI) is None


class TestTrend:
    def test_nessuno_storico_prima_della_soglia_restituisce_none(self):
        # Solo un punto recente, nessun dato risalente a 30gg fa:
        # il trend non è calcolabile.
        punti = [_punto(0, 30.0)]
        assert trend(punti, giorni=30, oggi=OGGI) is None

    def test_trend_positivo_quando_il_valore_recente_e_piu_alto(self):
        punti = [_punto(60, 20.0), _punto(0, 30.0)]
        risultato = trend(punti, giorni=30, oggi=OGGI)
        assert risultato is not None
        assert risultato > 0


class TestCalcolaAggregatoGiornaliero:
    def test_dizionario_vuoto_con_lista_vuota(self):
        risultato = calcola_aggregato_giornaliero([], oggi=OGGI)
        assert risultato["media"] is None
        assert risultato["media_pesata"] is None
        assert risultato["n_sondaggi"] == 0

    def test_media_semplice_e_pesata_coerenti_con_input_uniforme(self):
        punti = [_punto(0, 25.0), _punto(0, 35.0)]
        risultato = calcola_aggregato_giornaliero(punti, oggi=OGGI)
        assert risultato["media"] == pytest.approx(30.0)
        assert risultato["media_pesata"] == pytest.approx(30.0)
        assert risultato["n_sondaggi"] == 2
