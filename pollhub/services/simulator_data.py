"""Query e formattazione per la pagina "Simulatore": collega
`services/simulator.py` (puro, senza accesso al DB) ai dati reali —
partiti attivi, la loro coalizione, e la media pesata attuale come
valore di partenza modificabile dall'utente prima di far girare
l'allocazione seggi."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func
from sqlalchemy.orm import Session

from pollhub.models.aggregate import Aggregate
from pollhub.models.party import Coalition, Party
from pollhub.services.simulator import StabilicumLaw
from pollhub.services.trend_helpers import valori_partiti_a_data

_NOME_GRUPPO_INDIPENDENTI = "Liste indipendenti"


@dataclass
class RigaPartitoForm:
    sigla: str
    nome: str
    colore: str
    valore: str  # valore attuale, per precompilare il campo di input


@dataclass
class GruppoForm:
    nome: str
    colore: str
    partiti: list[RigaPartitoForm] = field(default_factory=list)


@dataclass
class RigaSeggi:
    nome: str
    colore: str
    seggi_camera: int
    seggi_senato: int
    larghezza_barra: int  # 0-100, quota dei seggi Camera assegnati sul totale simulato


@dataclass
class DatiSimulatore:
    ha_dati: bool
    legge_elettorale: str
    gruppi_form: list[GruppoForm] = field(default_factory=list)
    per_coalizione: list[RigaSeggi] = field(default_factory=list)
    per_partito: list[RigaSeggi] = field(default_factory=list)
    vincitore: str | None = None
    maggioranza_assoluta: bool = False
    totale_camera: int = 0
    totale_senato: int = 0
    seggi_camera_non_simulati: int = 0
    seggi_senato_non_simulati: int = 0
    premio_maggioranza: bool = False


def _parti_attive_con_coalizione(db: Session) -> list[tuple[Party, Coalition | None]]:
    return (
        db.query(Party, Coalition)
        .outerjoin(Coalition, Party.coalizione_id == Coalition.id)
        .filter(Party.attivo.is_(True))
        .all()
    )


def carica_simulatore(db: Session, override: dict[str, float] | None = None) -> DatiSimulatore:
    """Costruisce i dati per la pagina Simulatore. `override` è
    {sigla_partito: percentuale}: le sigle presenti sovrascrivono il
    valore attuale (dai sondaggi) prima di allocare i seggi — così il
    modulo resta puro lato form/route (nessun accesso a request qui)."""
    override = override or {}

    parties = _parti_attive_con_coalizione(db)
    if not parties:
        return DatiSimulatore(ha_dati=False, legge_elettorale=StabilicumLaw.nome)

    ultima_data = db.query(func.max(Aggregate.data)).scalar()
    valori_correnti = valori_partiti_a_data(db, ultima_data) if ultima_data else {}

    # Costruzione form: raggruppato per coalizione come nella pagina
    # Partiti, così l'utente riconosce subito lo stesso schieramento.
    gruppi_per_nome: dict[str, GruppoForm] = {}
    percentuali: dict[str, float] = {}
    coalizioni_partiti: dict[str, str] = {}

    for party, coalizione in parties:
        valore_corrente = valori_correnti.get(party.id, 0.0)
        valore_effettivo = override.get(party.sigla, valore_corrente)
        percentuali[party.sigla] = max(0.0, valore_effettivo)

        if coalizione is not None and coalizione.attivo:
            coalizioni_partiti[party.sigla] = coalizione.sigla or coalizione.nome
            nome_gruppo = coalizione.nome
            colore_gruppo = coalizione.colore or "#888888"
        else:
            nome_gruppo = _NOME_GRUPPO_INDIPENDENTI
            colore_gruppo = "#8a8880"

        gruppo = gruppi_per_nome.setdefault(nome_gruppo, GruppoForm(nome=nome_gruppo, colore=colore_gruppo))
        gruppo.partiti.append(
            RigaPartitoForm(
                sigla=party.sigla,
                nome=party.nome,
                colore=party.colore or colore_gruppo,
                valore=f"{percentuali[party.sigla]:.1f}",
            )
        )

    ordine_gruppi = sorted(
        (n for n in gruppi_per_nome if n != _NOME_GRUPPO_INDIPENDENTI),
        key=lambda n: sum(float(p.valore) for p in gruppi_per_nome[n].partiti),
        reverse=True,
    )
    if _NOME_GRUPPO_INDIPENDENTI in gruppi_per_nome:
        ordine_gruppi.append(_NOME_GRUPPO_INDIPENDENTI)
    gruppi_form = [gruppi_per_nome[n] for n in ordine_gruppi]

    legge = StabilicumLaw()
    risultato = legge.alloca_seggi(percentuali, coalizioni_partiti)

    mappa_nome_partito = {party.sigla: party.nome for party, _ in parties}
    mappa_colore_partito = {party.sigla: (party.colore or "#888888") for party, _ in parties}
    mappa_sigla_coalizione_nome = {
        (c.sigla or c.nome): c.nome for _, c in parties if c is not None and c.attivo
    }
    mappa_sigla_coalizione_colore = {
        (c.sigla or c.nome): (c.colore or "#888888") for _, c in parties if c is not None and c.attivo
    }

    seggi_camera_per_gruppo: dict[str, int] = risultato.dettaglio.get("seggi_camera_per_coalizione", {})
    per_coalizione = []
    for gruppo, seggi_camera in sorted(seggi_camera_per_gruppo.items(), key=lambda kv: kv[1], reverse=True):
        seggi_senato = sum(
            s for sigla, s in risultato.seggi_senato.items()
            if (coalizioni_partiti.get(sigla) or f"__solo__{sigla}") == gruppo
        )
        if gruppo.startswith("__solo__"):
            sigla_partito = gruppo.replace("__solo__", "")
            nome = mappa_nome_partito.get(sigla_partito, sigla_partito)
            colore = mappa_colore_partito.get(sigla_partito, "#888888")
        else:
            nome = mappa_sigla_coalizione_nome.get(gruppo, gruppo)
            colore = mappa_sigla_coalizione_colore.get(gruppo, "#888888")
        per_coalizione.append(
            RigaSeggi(
                nome=nome,
                colore=colore,
                seggi_camera=seggi_camera,
                seggi_senato=seggi_senato,
                larghezza_barra=min(round(seggi_camera / legge.TOTALE_CAMERA * 100), 100),
            )
        )

    per_partito = [
        RigaSeggi(
            nome=f"{sigla} — {mappa_nome_partito.get(sigla, sigla)}",
            colore=mappa_colore_partito.get(sigla, "#888888"),
            seggi_camera=seggi_camera,
            seggi_senato=risultato.seggi_senato.get(sigla, 0),
            larghezza_barra=min(round(seggi_camera / legge.TOTALE_CAMERA * 100), 100),
        )
        for sigla, seggi_camera in sorted(risultato.seggi_camera.items(), key=lambda kv: kv[1], reverse=True)
    ]

    if risultato.coalizione_vincente:
        vincitore = (
            mappa_nome_partito.get(risultato.coalizione_vincente, risultato.coalizione_vincente)
            if risultato.coalizione_vincente not in mappa_sigla_coalizione_nome
            else mappa_sigla_coalizione_nome[risultato.coalizione_vincente]
        )
    else:
        vincitore = None

    return DatiSimulatore(
        ha_dati=True,
        legge_elettorale="Stabilicum (2026)",
        premio_maggioranza=risultato.dettaglio.get("premio_maggioranza", False),
        gruppi_form=gruppi_form,
        per_coalizione=per_coalizione,
        per_partito=per_partito,
        vincitore=vincitore,
        maggioranza_assoluta=risultato.maggioranza_assoluta,
        totale_camera=legge.TOTALE_CAMERA,
        totale_senato=legge.TOTALE_SENATO,
        seggi_camera_non_simulati=risultato.dettaglio.get("seggi_camera_non_simulati_valle_aosta_estero", 0),
        seggi_senato_non_simulati=risultato.dettaglio.get("seggi_senato_non_simulati_valle_aosta_estero", 0),
    )
