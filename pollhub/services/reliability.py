"""Ricalcolo settimanale dell'affidabilità (pollsters.affidabilita) e
del bias (pollsters.bias), confrontando le previsioni storiche di
ogni istituto con i risultati elettorali reali più vicini nel tempo.

TODO: implementare la logica di confronto poll_results vs
election_results per le rilevazioni immediatamente precedenti a
ciascuna elezione.
"""

from __future__ import annotations


def ricalcola_affidabilita_istituti() -> None:
    raise NotImplementedError("Da implementare: confronto storico previsioni/risultati")
