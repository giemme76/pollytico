"""Normalizzazione dei nomi partito riportati dai crawler.

Ogni istituto scrive il nome del partito in modo diverso
("Fratelli d'Italia", "FdI", "Fratelli", ...). Questo modulo mappa
qualunque alias alla sigla univoca definita in `parties.sigla`,
usando la tabella `party_aliases` come fonte di verità.
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy.orm import Session

from pollhub.models.party import Party, PartyAlias


class UnknownPartyAliasError(Exception):
    """Sollevata quando un alias non è mappato e richiede intervento manuale."""


def _normalizza_testo(testo: str) -> str:
    return testo.strip().lower()


@lru_cache(maxsize=1)
def _cache_vuota() -> dict[str, str]:
    # Placeholder: la cache reale viene costruita per-sessione in
    # `carica_mappa_alias`, questo esiste solo per invalidazione esplicita.
    return {}


def carica_mappa_alias(db: Session) -> dict[str, str]:
    """Costruisce {alias_normalizzato: sigla_partito} da party_aliases."""
    righe = (
        db.query(PartyAlias.alias, Party.sigla)
        .join(Party, PartyAlias.party_id == Party.id)
        .all()
    )
    return {_normalizza_testo(alias): sigla for alias, sigla in righe}


def normalizza_partito(nome_raw: str, mappa_alias: dict[str, str]) -> str:
    """Restituisce la sigla univoca per un nome partito grezzo.

    Solleva UnknownPartyAliasError se l'alias non è ancora mappato:
    in tal caso va gestito dall'area amministrativa (nuovo alias o
    nuovo partito), MAI silenziosamente scartato o indovinato.
    """
    chiave = _normalizza_testo(nome_raw)
    if chiave not in mappa_alias:
        raise UnknownPartyAliasError(
            f"Alias non riconosciuto: {nome_raw!r}. "
            "Aggiungere una riga in party_aliases dall'area admin."
        )
    return mappa_alias[chiave]
