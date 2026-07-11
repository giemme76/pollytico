"""Ricalcolo settimanale dell'affidabilità (pollsters.affidabilita) e del
bias (pollsters.bias) di ogni istituto, confrontando l'ultimo sondaggio
pubblicato prima di ciascuna elezione con il risultato elettorale reale.

Le funzioni qui sono pure (nessun accesso al DB): prendono in input i
confronti già estratti e restituiscono i due numeri, così sono
testabili senza un database. L'orchestrazione (query, aggiornamento
`pollsters`, log in `crawler_runs`) vive in `scheduler/jobs.py`, con lo
stesso schema di separazione già usato per `aggregation.py`.

Definizioni scelte (dichiarate esplicitamente, non ovvie):

- affidabilita: 100 meno l'errore medio assoluto (MAE, in punti
  percentuali) tra sondaggio e risultato reale, scalato linearmente. La
  costante di scala è tarata sul benchmark citato da PolitPro (score
  80/100 per un istituto con scarto medio di 1.6 punti dai risultati
  reali): 100 - 1.6 * 12.5 = 80. È una scelta di calibrazione
  ragionevole ma arbitraria: da rivedere quando si avranno abbastanza
  dati storici italiani per una taratura empirica propria.
- bias: NON è l'errore medio semplice (che tende a cancellarsi se
  l'istituto sovrastima alcuni partiti e sottostima altri in modo
  scorrelato dagli schieramenti). È la differenza tra l'errore medio sui
  partiti di centrodestra e quello sui partiti di centrosinistra: un
  valore positivo indica che l'istituto tende a sovrastimare il
  centrodestra rispetto al centrosinistra (o viceversa se negativo).
  Se l'istituto non ha rilevato partiti di entrambe le coalizioni,
  si ricade sull'errore medio semplice (meno informativo ma meglio di
  niente).
"""

from __future__ import annotations

from dataclasses import dataclass

FATTORE_SCALA_AFFIDABILITA = 12.5


@dataclass
class ConfrontoPartito:
    """Un singolo confronto tra la percentuale data da un istituto per un
    partito (nell'ultimo sondaggio prima di un'elezione) e la percentuale
    reale ottenuta da quel partito in quell'elezione."""

    party_id: int
    coalizione_sigla: str | None
    percentuale_sondaggio: float
    percentuale_reale: float

    @property
    def errore(self) -> float:
        """Errore CON segno: positivo = l'istituto ha sovrastimato il partito."""
        return self.percentuale_sondaggio - self.percentuale_reale


def calcola_affidabilita_e_bias(
    confronti: list[ConfrontoPartito],
) -> tuple[float | None, float | None]:
    """Restituisce (affidabilita 0-100, bias con segno) per un istituto,
    oppure (None, None) se non ci sono confronti disponibili (istituto
    troppo nuovo, nessuna elezione ancora coperta)."""
    if not confronti:
        return None, None

    mae = sum(abs(c.errore) for c in confronti) / len(confronti)
    affidabilita = round(max(0.0, min(100.0, 100.0 - mae * FATTORE_SCALA_AFFIDABILITA)), 2)

    errori_cdx = [c.errore for c in confronti if c.coalizione_sigla == "CDX"]
    errori_csx = [c.errore for c in confronti if c.coalizione_sigla == "CSX"]
    if errori_cdx and errori_csx:
        bias = (sum(errori_cdx) / len(errori_cdx)) - (sum(errori_csx) / len(errori_csx))
    else:
        bias = sum(c.errore for c in confronti) / len(confronti)

    return affidabilita, round(bias, 2)
