"""Test dell'inserimento manuale di un sondaggio."""

from __future__ import annotations

from datetime import date

import pytest

from pollhub.models.party import Party
from pollhub.models.poll import Poll
from pollhub.services.manual_poll import (
    InserimentoManualeError,
    inserisci_sondaggio_manuale,
    parse_percentuali,
)


class TestParsePercentuali:
    def test_separatori_misti_e_virgola_decimale(self):
        assert parse_percentuali("FDI=28.5 PD=20,9; M5S=12.4") == {"FDI": 28.5, "PD": 20.9, "M5S": 12.4}

    def test_virgola_come_separatore_tra_coppie(self):
        assert parse_percentuali("FDI=28.5, PD=20.9,+EU=1.2") == {"FDI": 28.5, "PD": 20.9, "+EU": 1.2}

    def test_formato_errato(self):
        with pytest.raises(InserimentoManualeError):
            parse_percentuali("FDI 28.5")

    def test_valore_non_numerico_o_fuori_range(self):
        with pytest.raises(InserimentoManualeError):
            parse_percentuali("FDI=abc")
        with pytest.raises(InserimentoManualeError):
            parse_percentuali("FDI=140")

    def test_vuoto(self):
        with pytest.raises(InserimentoManualeError):
            parse_percentuali("   ")


class TestInserisciSondaggioManuale:
    def test_inserisce_sondaggio_e_risultati(self, db_session, fixture_base):
        db_session.add(Party(nome="Partito Democratico", sigla="PD", colore="#e00", attivo=True))
        db_session.commit()

        esito = inserisci_sondaggio_manuale(
            db_session, istituto="SWG", data=date(2026, 11, 17), committente="La7",
            percentuali={"fdi": 28.5, "PD": 20.9}, indecisi=15.0,
        )

        assert esito.inserito and esito.n_risultati == 2
        poll = db_session.query(Poll).filter(Poll.id == esito.poll_id).one()
        assert poll.data_rilevazione == date(2026, 11, 17)
        assert poll.committente == "La7"
        assert poll.inserito_da == "manuale"
        assert float(poll.indecisi) == 15.0
        assert sorted(float(r.percentuale) for r in poll.risultati) == [20.9, 28.5]

    def test_idempotente_nessun_duplicato(self, db_session, fixture_base):
        args = dict(istituto="SWG", data=date(2026, 11, 17), committente="La7", percentuali={"FDI": 28.5})
        primo = inserisci_sondaggio_manuale(db_session, **args)
        secondo = inserisci_sondaggio_manuale(db_session, **args)

        assert primo.inserito is True
        assert secondo.inserito is False
        assert db_session.query(Poll).count() == 1

    def test_partito_sconosciuto_e_errore_e_non_scrive_nulla(self, db_session, fixture_base):
        with pytest.raises(InserimentoManualeError, match="XYZ"):
            inserisci_sondaggio_manuale(
                db_session, istituto="SWG", data=date(2026, 11, 17),
                percentuali={"FDI": 28.5, "XYZ": 1.0},
            )
        assert db_session.query(Poll).count() == 0
