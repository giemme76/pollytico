"""Query dedicate alla pagina "Istituti": ogni istituto attivo con
numero di sondaggi raccolti, data dell'ultimo, e affidabilità/bias
(quando già calcolati dal job settimanale, vedi services/reliability.py
— un istituto nuovo che non ha ancora coperto un'elezione mostra "n/d"
invece di un punteggio inventato)."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func
from sqlalchemy.orm import Session

from pollhub.models.poll import Poll
from pollhub.models.pollster import Pollster
from pollhub.services.formatting import formatta_data_breve
from pollhub.services.trend_helpers import COLORE_MUTO, bucket_affidabilita

# Sotto questa soglia (punti percentuali) il bias non viene presentato
# come una tendenza reale: con pochi confronti elettorali un bias
# piccolo è probabilmente rumore statistico più che un pattern.
_SOGLIA_BIAS_RILEVANTE = 1.0


@dataclass
class RigaIstituto:
    nome: str
    sito: str | None
    numero_sondaggi: int
    ultimo_sondaggio: str
    affidabilita_etichetta: str
    affidabilita_sfondo: str
    affidabilita_colore: str
    bias_etichetta: str
    bias_colore: str


@dataclass
class DatiIstituti:
    ha_dati: bool = False
    istituti: list[RigaIstituto] = field(default_factory=list)


def _bias_etichetta_colore(bias: float | None) -> tuple[str, str]:
    if bias is None:
        return "n/d", COLORE_MUTO
    if bias > _SOGLIA_BIAS_RILEVANTE:
        return f"tende a sovrastimare il Centrodestra ({bias:+.1f})", "#2f6fb0"
    if bias < -_SOGLIA_BIAS_RILEVANTE:
        return f"tende a sovrastimare il Centrosinistra ({bias:+.1f})", "#b0392f"
    return "nessun bias rilevante", COLORE_MUTO


def carica_istituti(db: Session) -> DatiIstituti:
    """Costruisce l'elenco per la pagina "Istituti", nella forma già
    pronta per il template, sullo stesso modello delle altre pagine."""
    pollster_rows = db.query(Pollster).filter(Pollster.attivo.is_(True)).all()
    if not pollster_rows:
        return DatiIstituti(ha_dati=False)

    conteggi = dict(
        db.query(Poll.pollster_id, func.count(Poll.id))
        .filter(Poll.stato == "attivo")
        .group_by(Poll.pollster_id)
        .all()
    )
    ultime_date = dict(
        db.query(Poll.pollster_id, func.max(Poll.data_rilevazione))
        .filter(Poll.stato == "attivo")
        .group_by(Poll.pollster_id)
        .all()
    )

    istituti = []
    for p in pollster_rows:
        affidabilita = float(p.affidabilita) if p.affidabilita is not None else None
        if affidabilita is not None:
            etichetta_aff, sfondo_aff, colore_aff = bucket_affidabilita(affidabilita)
        else:
            etichetta_aff, sfondo_aff, colore_aff = "n/d", "rgba(26,26,26,0.06)", COLORE_MUTO

        bias = float(p.bias) if p.bias is not None else None
        etichetta_bias, colore_bias = _bias_etichetta_colore(bias)

        ultima_data = ultime_date.get(p.id)

        istituti.append(
            RigaIstituto(
                nome=p.nome,
                sito=p.sito,
                numero_sondaggi=conteggi.get(p.id, 0),
                ultimo_sondaggio=formatta_data_breve(ultima_data) if ultima_data else "—",
                affidabilita_etichetta=etichetta_aff,
                affidabilita_sfondo=sfondo_aff,
                affidabilita_colore=colore_aff,
                bias_etichetta=etichetta_bias,
                bias_colore=colore_bias,
            )
        )

    # Istituti con più sondaggi raccolti prima (i più rilevanti per
    # l'utente), a parità di conteggio quelli con affidabilità nota
    # prima di quelli "n/d".
    istituti.sort(key=lambda r: (r.numero_sondaggi, r.affidabilita_etichetta != "n/d"), reverse=True)

    return DatiIstituti(ha_dati=True, istituti=istituti)
