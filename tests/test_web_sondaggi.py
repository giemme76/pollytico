"""Test a livello di route per /sondaggi, in particolare per il
bottone 'Condividi' aggiunto a ciascuna card (stesso pattern
riusabile .ptc-btn-condividi / data-condividi-target della home,
spostato in base.html)."""

from __future__ import annotations

from datetime import date, timedelta

from tests.conftest import crea_sondaggio


def test_sondaggi_senza_dati_risponde_200(client):
    r = client.get("/sondaggi")
    assert r.status_code == 200
    assert "Nessun sondaggio ancora importato" in r.text


def test_bottone_condividi_per_ogni_card_sondaggio(client, db_session, fixture_base):
    oggi = date(2026, 7, 19)
    crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], oggi, 40.0)
    crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], oggi - timedelta(days=7), 39.0)

    r = client.get("/sondaggi")
    assert r.status_code == 200
    # Due sondaggi -> due bottoni, ciascuno con target dedicato
    # (id univoco per card, non uno unico condiviso).
    assert r.text.count('class="ptc-btn-condividi"') == 2
    assert 'data-condividi-target="ptc-condividi-sondaggio-1"' in r.text
    assert 'id="ptc-condividi-sondaggio-1"' in r.text
    assert 'data-condividi-target="ptc-condividi-sondaggio-2"' in r.text
    assert 'id="ptc-condividi-sondaggio-2"' in r.text


def test_html2canvas_caricato_anche_su_sondaggi(client):
    # Lo script di condivisione ora vive in base.html: deve comparire
    # su qualunque pagina, non solo sulla home.
    r = client.get("/sondaggi")
    assert "html2canvas" in r.text
