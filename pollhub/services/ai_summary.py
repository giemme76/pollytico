"""Generazione di commenti automatici sui trend dei sondaggi.

Per evitare che un LLM sintetizzi liberamente i numeri (rischio di
errori di arrotondamento presentati come trend reali, vedi discussione
in fase di design), il testo è generato riempiendo template fissi con
variabili già calcolate in Python da aggregation.py. L'LLM, se usato,
riceve solo le frasi già corrette e al massimo le riformula nello
stile, non ricalcola i numeri.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class VariazionePartito:
    sigla: str
    nome: str
    variazione_punti: float  # già arrotondata, es. +0.6 o -0.3
    periodo_giorni: int = 28


_SOGLIA_STABILE = 0.2  # sotto questa soglia (in valore assoluto) si considera stabile


def _descrivi_variazione(v: VariazionePartito) -> str:
    if abs(v.variazione_punti) < _SOGLIA_STABILE:
        return f"{v.nome} resta stabile"
    verbo = "cresce" if v.variazione_punti > 0 else "scende"
    return (
        f"{v.nome} {verbo} di {abs(v.variazione_punti):.1f} punti "
        f"rispetto alla media delle ultime {v.periodo_giorni // 7} settimane"
    )


def genera_commento(variazioni: list[VariazionePartito]) -> str:
    """Combina le frasi già corrette in un unico commento leggibile.

    Nessun numero viene generato o modificato qui: le variazioni sono
    un input già calcolato e validato da aggregation.py.
    """
    frasi = [_descrivi_variazione(v) for v in variazioni]
    return ". ".join(frasi) + "." if frasi else ""
