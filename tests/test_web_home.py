"""Test a livello di route per la home: verifica che la pagina renda
senza errori sia a vuoto sia con dati, e che le modifiche di stile
fatte in questa sessione (sfondo floralwhite di header/footer/nav, le
due righe di data sotto l'header) siano davvero presenti nell'HTML
prodotto — non solo nel file sorgente."""

from __future__ import annotations

from datetime import date, timedelta

from pollhub.models.aggregate import Aggregate
from tests.conftest import crea_sondaggio


def test_home_senza_dati_risponde_200(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Pollytico" in r.text


def test_home_con_dati_risponde_200(client, db_session, fixture_base):
    oggi = date(2026, 7, 19)
    for i in range(0, 60, 5):
        d = oggi - timedelta(days=i)
        crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], d, 40.0)
        db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=d, media_pesata=40.0))
    db_session.commit()

    r = client.get("/")
    assert r.status_code == 200
    assert "Centrodestra" in r.text


def test_header_footer_nav_sono_floralwhite(client):
    r = client.get("/")
    html = r.text
    assert "rgba(255, 250, 240, 0.94)" in html  # header
    assert "background:floralwhite" in html  # footer
    assert "rgba(255, 250, 240, 0.96)" in html  # nav in basso


def test_date_aggiornamento_e_sondaggio_sotto_header(client, db_session, fixture_base):
    oggi = date(2026, 7, 19)
    crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], oggi - timedelta(days=5), 40.0)
    db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=oggi, media_pesata=40.0))
    db_session.commit()

    r = client.get("/")
    assert "Ultimo aggiornamento" in r.text
    assert "Ultimo sondaggio" in r.text
