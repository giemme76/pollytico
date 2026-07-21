"""Test per il redirect 301 dal vecchio dominio (giemme76.com/pollytico/)
al nuovo dominio principale pollytico.it, impostato in occasione
dell'acquisto del dominio (luglio 2026). Il redirect deve scattare SOLO
per l'host legacy: qualunque altro host (incluso pollytico.it stesso,
localhost usato nei test, o un dominio di sviluppo) deve continuare a
servire l'app normalmente."""

from __future__ import annotations


def test_host_legacy_viene_rediretto_301(client):
    r = client.get("/", headers={"host": "giemme76.com"}, follow_redirects=False)
    assert r.status_code == 301
    assert r.headers["location"] == "https://pollytico.it/"


def test_host_legacy_con_www_viene_rediretto(client):
    r = client.get("/sondaggi", headers={"host": "www.giemme76.com"}, follow_redirects=False)
    assert r.status_code == 301
    assert r.headers["location"] == "https://pollytico.it/sondaggi"


def test_query_string_viene_preservata_nel_redirect(client):
    r = client.get("/?range=90", headers={"host": "giemme76.com"}, follow_redirects=False)
    assert r.status_code == 301
    assert r.headers["location"] == "https://pollytico.it/?range=90"


def test_host_nuovo_dominio_non_viene_rediretto(client):
    r = client.get("/", headers={"host": "pollytico.it"})
    assert r.status_code == 200


def test_host_qualunque_altro_non_viene_rediretto(client):
    # Il TestClient di default usa già un host generico ("testserver"):
    # verifica esplicita che l'assenza dell'header legacy non scateni
    # comunque un redirect per errore.
    r = client.get("/")
    assert r.status_code == 200
