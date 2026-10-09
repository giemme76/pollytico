"""Test per StabilicumLaw (proporzionale con premio al 42%)."""

from __future__ import annotations

from pollhub.services.simulator import StabilicumLaw, get_electoral_law

COAL = {"FDI": "CDX", "FI": "CDX", "LEGA": "CDX", "PD": "CSX", "AVS": "CSX"}


def _seggi_gruppo(seggi, partiti):
    return sum(seggi.get(p, 0) for p in partiti)


def test_registrata_nel_factory():
    assert isinstance(get_electoral_law("stabilicum"), StabilicumLaw)


def test_premio_scatta_sopra_42():
    pct = {"FDI": 30.0, "FI": 8.0, "LEGA": 7.0, "PD": 22.0, "AVS": 6.0, "M5S": 12.0, "AZ": 5.0}
    r = StabilicumLaw().alloca_seggi(pct, COAL)
    assert r.dettaglio["premio_maggioranza"] is True
    assert r.dettaglio["gruppo_premiato"] == "CDX"
    cdx = _seggi_gruppo(r.seggi_camera, ["FDI", "FI", "LEGA"])
    assert cdx > 392 * 0.45  # sopra la quota proporzionale pura
    assert cdx <= 220
    assert sum(r.seggi_camera.values()) == 392
    assert sum(r.seggi_senato.values()) == 196


def test_nessun_premio_sotto_42_proporzionale_puro():
    pct = {"FDI": 28.0, "FI": 7.0, "LEGA": 6.0, "PD": 24.0, "AVS": 7.0, "M5S": 12.0, "AZ": 5.0, "IV": 4.0}
    r = StabilicumLaw().alloca_seggi(pct, COAL)
    assert r.dettaglio["premio_maggioranza"] is False
    assert sum(r.seggi_camera.values()) == 392


def test_tetto_220_camera_e_113_senato():
    # 43% -> ~169 seggi puri + 70 = 239: il premio viene troncato a 220
    pct = {"FDI": 30.0, "FI": 7.0, "LEGA": 6.0, "PD": 27.0, "M5S": 18.0, "AZ": 12.0}
    r = StabilicumLaw().alloca_seggi(pct, COAL)
    assert _seggi_gruppo(r.seggi_camera, ["FDI", "FI", "LEGA"]) == 220
    assert _seggi_gruppo(r.seggi_senato, ["FDI", "FI", "LEGA"]) == 113
    assert _seggi_gruppo(r.seggi_camera, ["FDI", "FI", "LEGA"]) <= 220
    assert _seggi_gruppo(r.seggi_senato, ["FDI", "FI", "LEGA"]) <= 113


def test_sbarramento_lista_sotto_3():
    pct = {"FDI": 30.0, "PD": 30.0, "M5S": 20.0, "XX": 2.0}
    r = StabilicumLaw().alloca_seggi(pct, {})
    assert "XX" not in r.seggi_camera


def test_vincitore_con_premio_ha_maggioranza_assoluta():
    pct = {"FDI": 35.0, "FI": 8.0, "PD": 25.0, "M5S": 15.0, "AVS": 6.0}
    r = StabilicumLaw().alloca_seggi(pct, {"FDI": "CDX", "FI": "CDX", "PD": "CSX", "AVS": "CSX"})
    assert r.coalizione_vincente == "CDX"
    assert r.maggioranza_assoluta is True
