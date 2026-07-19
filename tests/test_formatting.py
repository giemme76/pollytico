from __future__ import annotations

from datetime import date

import pytest

from pollhub.services.formatting import (
    etichetta_breve_coalizione,
    formatta_data_breve,
    formatta_data_estesa,
    formatta_intero_migliaia,
)


class TestFormattaData:
    def test_data_breve(self):
        assert formatta_data_breve(date(2026, 7, 19)) == "19 lug"

    def test_data_estesa(self):
        # Il formato "19 Luglio 2026" richiesto esplicitamente
        # dall'utente per le due righe di data sotto l'header della home.
        assert formatta_data_estesa(date(2026, 7, 19)) == "19 Luglio 2026"

    def test_data_estesa_gennaio(self):
        assert formatta_data_estesa(date(2026, 1, 1)) == "1 Gennaio 2026"


class TestEtichettaBreveCoalizione:
    @pytest.mark.parametrize(
        "nome,atteso",
        [
            ("Centrodestra", "CDX"),
            ("Centrosinistra", "CSX"),
            ("Movimento 5 Stelle", "M5S"),
            ("Terzo Polo", "TP"),
        ],
    )
    def test_coalizioni_mappate(self, nome, atteso):
        assert etichetta_breve_coalizione(nome, sigla=None) == atteso

    def test_coalizione_non_mappata_usa_la_sigla(self):
        assert etichetta_breve_coalizione("Una Coalizione Nuova", sigla="UCN") == "UCN"

    def test_coalizione_non_mappata_senza_sigla_usa_le_iniziali(self):
        assert etichetta_breve_coalizione("Indipendenti", sigla=None) == "IND"


class TestFormattaInteroMigliaia:
    @pytest.mark.parametrize(
        "numero,atteso",
        [
            (0, "0"),
            (999, "999"),
            (1000, "1.000"),
            (1234567, "1.234.567"),
        ],
    )
    def test_separatore_migliaia_italiano(self, numero, atteso):
        assert formatta_intero_migliaia(numero) == atteso
