from __future__ import annotations

import pytest

from pollhub.models.party import Party, PartyAlias
from pollhub.services.normalization import (
    UnknownPartyAliasError,
    carica_mappa_alias,
    normalizza_partito,
)


@pytest.fixture()
def mappa_alias(db_session):
    partito = Party(nome="Fratelli d'Italia", sigla="FDI", attivo=True)
    db_session.add(partito)
    db_session.commit()
    db_session.add_all(
        [
            PartyAlias(party_id=partito.id, alias="FdI", fonte="test"),
            PartyAlias(party_id=partito.id, alias="Fratelli d'Italia", fonte="test"),
        ]
    )
    db_session.commit()
    return carica_mappa_alias(db_session)


class TestNormalizzaPartito:
    def test_alias_esatto(self, mappa_alias):
        assert normalizza_partito("FdI", mappa_alias) == "FDI"

    def test_alias_case_insensitive_e_con_spazi(self, mappa_alias):
        assert normalizza_partito("  FDI  ".lower(), mappa_alias) == "FDI"

    def test_alias_sconosciuto_solleva_eccezione_dedicata(self, mappa_alias):
        # Deliberato: un alias non mappato NON deve essere scartato in
        # silenzio né indovinato, deve richiedere intervento manuale
        # dall'area admin (vedi commento in normalization.py).
        with pytest.raises(UnknownPartyAliasError):
            normalizza_partito("Partito Mai Visto", mappa_alias)
