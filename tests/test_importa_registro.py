"""Test dell'importazione dal registro ufficiale dei soli sondaggi "ok"."""

from __future__ import annotations

from datetime import date

import pytest

from pollhub.crawler.registro_ufficiale_client import Dettaglio, RegistroError, RigaElenco
from pollhub.models.crawler_run import CrawlerRun
from pollhub.models.party import Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from pollhub.scheduler import jobs
from pollhub.services.importa_registro import data_di_partenza, importa_dal_registro

OK = """Domanda:
Intenzioni di voto
Risposta:
Fratelli d'Italia 28,0
Partito Democratico 21,0
Movimento 5 Stelle 13,0
Forza Italia 8,0
Lega 6,0
Altri 24,0
"""
OK_DIVERSO = OK.replace("28,0", "27,0").replace("21,0", "22,0")
DUBBIO = OK.replace("Altri 24,0", "Altri 80,0")


def _riga(giorno, realizzatore="SWG S.p.A.", committente="La7", titolo="intenzioni di voto"):
    return RigaElenco(giorno, realizzatore, committente, titolo, ("b", "v"))


class FintoRegistro:
    def __init__(self, voci):
        self.voci = voci  # [(riga, testo | Exception, estensione)]

    def elenca(self, dal=None, pagine_max=5):
        for i, (riga, _, _) in enumerate(self.voci):
            if dal is None or riga.data_inserimento >= dal:
                yield riga, i

    def dettaglio(self, riga, pagina):
        _, testo, estensione = self.voci[pagina]
        if isinstance(testo, Exception):
            raise testo
        return Dettaglio(meta={"estensione": estensione}, html="", pdf=testo.encode())


@pytest.fixture()
def partiti(db_session):
    db_session.add_all([Party(nome=s, sigla=s, colore="#000", attivo=True) for s in ("FDI", "PD", "M5S", "FI", "LEGA")])
    db_session.add(Pollster(nome="SWG", slug="swg"))
    db_session.commit()


def _importa(db, voci, scrivi=True):
    return importa_dal_registro(
        db, FintoRegistro(voci), dal=date(2026, 11, 11), scrivi=scrivi, leggi_testo=lambda b: b.decode()
    )


def _esiti(risultato):
    return [v.esito for v in risultato]


def test_importa_solo_gli_ok_nazionali(db_session, partiti):
    esiti = _importa(db_session, [
        (_riga(date(2026, 12, 1)), OK, "Italia"),
        (_riga(date(2026, 11, 30), "Ipsos Doxa"), DUBBIO, "Italia"),
        (_riga(date(2026, 11, 29), "tecnè srl"), OK, "Regione Liguria"),
        (_riga(date(2026, 11, 28), "Youtrend"), RegistroError("giù"), "Italia"),
    ])
    assert _esiti(esiti) == ["importato", "da_controllare", "non_nazionale", "errore"]
    poll = db_session.query(Poll).one()
    assert poll.pollster.slug == "swg"
    assert poll.data_rilevazione == poll.data_pubblicazione == date(2026, 12, 1)
    assert (poll.committente, poll.note, poll.inserito_da, poll.stato) == (
        "La7", "intenzioni di voto", "registro_ufficiale", "attivo")
    assert sorted(float(r.percentuale) for r in poll.risultati) == [6, 8, 13, 21, 28]
    # nessun istituto creato per i sondaggi scartati
    assert db_session.query(Pollster).count() == 1


def test_in_prova_non_scrive_nulla(db_session, partiti):
    esiti = _importa(db_session, [(_riga(date(2026, 12, 1), "Only Numbers"), OK, "Italia")], scrivi=False)
    assert _esiti(esiti) == ["importato"]
    assert db_session.query(Poll).count() == 0
    assert db_session.query(PollResult).count() == 0
    assert db_session.query(Pollster).count() == 1


def test_rieseguibile_senza_duplicati(db_session, partiti):
    voci = [(_riga(date(2026, 12, 1)), OK, "Italia")]
    _importa(db_session, voci)
    assert _esiti(_importa(db_session, voci)) == ["gia_presente"]
    assert db_session.query(Poll).count() == 1


@pytest.mark.parametrize("scrivi", [True, False])
def test_stessi_valori_ripubblicati_non_contano_due_volte(db_session, partiti, scrivi):
    voci = [
        (_riga(date(2026, 12, 1)), OK, "Italia"),
        (_riga(date(2026, 11, 28), committente="Altro"), OK, "Italia"),
        (_riga(date(2026, 11, 24)), OK_DIVERSO, "Italia"),
    ]
    assert _esiti(_importa(db_session, voci, scrivi=scrivi)) == ["importato", "doppione", "importato"]


def test_non_duplica_un_inserimento_manuale_vicino(db_session, partiti):
    swg = db_session.query(Pollster).one()
    db_session.add(Poll(pollster_id=swg.id, data_rilevazione=date(2026, 11, 30),
                        data_pubblicazione=date(2026, 11, 30), inserito_da="manuale", stato="attivo"))
    db_session.commit()
    assert _esiti(_importa(db_session, [(_riga(date(2026, 12, 1)), OK, "Italia")])) == ["vicino_a_manuale"]


@pytest.mark.parametrize("oggi, attesa", [
    (date(2026, 12, 5), date(2026, 11, 21)),  # ultimi 14 giorni
    (date(2026, 11, 15), date(2026, 11, 11)),  # mai prima dell'inizio della raccolta
])
def test_data_di_partenza(oggi, attesa):
    assert data_di_partenza(oggi) == attesa


def test_il_job_orario_non_legge_piu_il_mirror(db_session, monkeypatch):
    def vietato(*a, **k):
        raise AssertionError("il mirror non va piu' letto")

    monkeypatch.setattr(jobs, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(jobs, "_fetch_csv_registro_nazionale", vietato)
    jobs.job_controlla_nuovi_sondaggi()
    assert db_session.query(CrawlerRun).filter(CrawlerRun.tipo_job == "registro_nazionale").count() == 0
