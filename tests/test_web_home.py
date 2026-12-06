"""Test a livello di route per la home: verifica che la pagina renda
senza errori sia a vuoto sia con dati, e che le modifiche di stile
fatte in questa sessione (sfondo floralwhite di header/footer/nav, le
due righe di data sotto l'header) siano davvero presenti nell'HTML
prodotto — non solo nel file sorgente."""

from __future__ import annotations

from datetime import date, timedelta

from pollhub.models.aggregate import Aggregate
from pollhub.models.party import Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from tests.conftest import crea_sondaggio


def test_box_descrizione_e_link_x_sempre_presente(client):
    # Il box "cosa fa Pollytico" + link a X deve comparire sia nello
    # stato vuoto (nessun dato) sia con dati, perché sta fuori dal
    # blocco {% if dati.ha_dati %}.
    r = client.get("/")
    assert "Pollytico scansiona ogni giorno i sondaggi politici" in r.text
    assert 'href="https://x.com/pollyticoit?s=11"' in r.text
    assert "Seguici su X" in r.text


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
    assert "Primi 8 partiti" in r.text
    assert "Andamento" not in r.text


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


def test_bottoni_condividi_presenti_con_dati(client, db_session, fixture_base):
    oggi = date(2026, 7, 19)
    crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], oggi - timedelta(days=5), 40.0)
    db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=oggi, media_pesata=40.0))
    db_session.commit()

    r = client.get("/")
    # Due bottoni "Condividi" (card di riepilogo + coalizioni e liste),
    # entrambi con la stessa classe/pattern data-condividi-target.
    assert r.text.count('class="ptc-btn-condividi"') == 2
    assert 'data-condividi-target="ptc-condividi-area"' in r.text
    assert 'id="ptc-condividi-area"' in r.text
    assert 'data-condividi-target="ptc-condividi-area-composizione"' in r.text
    assert 'id="ptc-condividi-area-composizione"' in r.text
    assert "html2canvas" in r.text


def test_bottone_condividi_assente_senza_dati(client):
    # Stato vuoto: niente card da catturare, il bottone non deve
    # comparire (evita un click che catturerebbe un'area inesistente).
    r = client.get("/")
    assert 'class="ptc-btn-condividi"' not in r.text


def test_quarta_forza_e_box_indecisi_affluenza_in_home(client, db_session, fixture_base):
    oggi = date(2026, 7, 19)
    for i in range(0, 60, 5):
        d = oggi - timedelta(days=i)
        crea_sondaggio(db_session, fixture_base["pollster"], fixture_base["partito"], d, 40.0)
        db_session.add(Aggregate(party_id=fixture_base["partito"].id, data=d, media_pesata=40.0))

    # Lista indipendente (senza coalizione): deve comparire tra le card
    # di riepilogo come "quarta forza" accanto alle coalizioni.
    azione = Party(nome="Azione", sigla="AZ", colore="#00a3e0", attivo=True, coalizione=None)
    db_session.add(azione)
    db_session.commit()
    for i in range(0, 60, 5):
        d = oggi - timedelta(days=i)
        crea_sondaggio(db_session, fixture_base["pollster"], azione, d, 3.5)

    # Sondaggio Demopolis con indecisi/affluenza, per i due box sotto le card.
    demopolis = Pollster(nome="Demopolis", slug="demopolis", affidabilita=88.0)
    db_session.add(demopolis)
    db_session.commit()
    poll_demo = Poll(
        pollster=demopolis, data_rilevazione=date(2026, 6, 30), data_pubblicazione=date(2026, 6, 30),
        stato="attivo", campione=1000, indecisi=17.0, affluenza=66.0,
    )
    db_session.add(poll_demo)
    db_session.flush()
    db_session.add(PollResult(poll_id=poll_demo.id, party_id=fixture_base["partito"].id, percentuale=40.0))
    db_session.commit()

    r = client.get("/")
    assert r.status_code == 200
    assert "Azione" in r.text
    assert "Indecisi" in r.text
    assert "Affluenza probabile" in r.text
    assert "17" in r.text
    assert "66" in r.text


def test_footer_link_a_repository_e_autore(client):
    footer = client.get("/").text.split("<footer", 1)[1].split("</footer>", 1)[0]
    assert footer.count("href=") == 3
    assert 'href="https://github.com/giemme76/pollytico"' in footer
    assert 'href="https://giemme76.com/"' in footer
    assert 'href="https://www.linkedin.com/company/giemme76/"' in footer
