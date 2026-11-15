"""Test del webhook di deploy: firma HMAC, filtro su evento/branch, e che
senza segreto configurato l'endpoint resti spento."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest

from pollhub.api import deploy_webhook

SEGRETO = "segreto-di-test"


def _firma(corpo: bytes, segreto: str = SEGRETO) -> str:
    return "sha256=" + hmac.new(segreto.encode(), corpo, hashlib.sha256).hexdigest()


def _chiama(client, payload: dict, evento: str = "push", firma: str | None = None):
    corpo = json.dumps(payload).encode()
    intestazioni = {"X-GitHub-Event": evento, "Content-Type": "application/json"}
    intestazioni["X-Hub-Signature-256"] = firma if firma is not None else _firma(corpo)
    return client.post("/api/deploy-webhook", content=corpo, headers=intestazioni)


@pytest.fixture
def deploy_lanciati(monkeypatch):
    chiamate = []
    monkeypatch.setattr(deploy_webhook, "_avvia_deploy", lambda: chiamate.append(1))
    monkeypatch.setenv("DEPLOY_WEBHOOK_SECRET", SEGRETO)
    return chiamate


def test_senza_segreto_endpoint_spento(client, monkeypatch):
    monkeypatch.delenv("DEPLOY_WEBHOOK_SECRET", raising=False)
    r = client.post("/api/deploy-webhook", content=b"{}")
    assert r.status_code == 503


def test_firma_mancante_o_errata_rifiutata(client, deploy_lanciati):
    corpo = b'{"ref": "refs/heads/main"}'
    senza = client.post("/api/deploy-webhook", content=corpo, headers={"X-GitHub-Event": "push"})
    sbagliata = _chiama(client, {"ref": "refs/heads/main"}, firma=_firma(corpo, "altro-segreto"))
    assert senza.status_code == 401
    assert sbagliata.status_code == 401
    assert deploy_lanciati == []


def test_ping_risponde_senza_deploy(client, deploy_lanciati):
    r = _chiama(client, {"zen": "ciao"}, evento="ping")
    assert r.status_code == 200
    assert deploy_lanciati == []


def test_push_su_main_avvia_deploy(client, deploy_lanciati):
    r = _chiama(client, {"ref": "refs/heads/main"})
    assert r.status_code == 202
    assert deploy_lanciati == [1]


def test_push_su_altro_branch_ignorato(client, deploy_lanciati):
    r = _chiama(client, {"ref": "refs/heads/feature-x"})
    assert r.status_code == 200
    assert r.json()["status"] == "ignorato"
    assert deploy_lanciati == []


def test_evento_diverso_da_push_ignorato(client, deploy_lanciati):
    r = _chiama(client, {"ref": "refs/heads/main"}, evento="issues")
    assert r.status_code == 200
    assert deploy_lanciati == []
