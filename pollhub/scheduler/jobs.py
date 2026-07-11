"""Job schedulati (sez. 9 del documento requisiti):

- ogni ora: controlla nuovi sondaggi (esegue tutti i crawler attivi)
- ogni notte: ricalcola aggregati
- ogni settimana: ricalcola affidabilità istituti

Ogni job registra la propria esecuzione in `crawler_runs` (log
consultabile dall'area admin, sez. 13) e non lascia mai la sessione DB
in uno stato sporco: in caso di eccezione fa rollback e marca la run
come 'errore', poi rilancia l'eccezione perché lo scheduler la registri.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from pollhub.crawler import REGISTRO_CRAWLER
from pollhub.db.session import SessionLocal
from pollhub.models.aggregate import Aggregate
from pollhub.models.crawler_run import CrawlerRun
from pollhub.models.party import Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from pollhub.services.aggregation import PuntoSondaggio, calcola_aggregato_giornaliero
from pollhub.services.normalization import (
    UnknownPartyAliasError,
    carica_mappa_alias,
    normalizza_partito,
)

logger = logging.getLogger("pollhub.scheduler")

# Finestra di storico caricata per calcolare gli aggregati. Deve coprire
# almeno trend90 con margine: 400 giorni bastano anche se un partito ha
# poche rilevazioni recenti. TODO: sostituire con una tabella di
# statistiche pre-aggregate se le query diventano un collo di bottiglia.
FINESTRA_STORICO_GIORNI = 400


def _apri_run(db: Session, tipo_job: str, pollster_id: int | None = None) -> CrawlerRun:
    run = CrawlerRun(
        pollster_id=pollster_id,
        tipo_job=tipo_job,
        iniziato_il=datetime.utcnow(),
        stato="in_corso",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _chiudi_run(db: Session, run: CrawlerRun, *, stato: str, messaggio: str, n: int | None = None) -> None:
    run.terminato_il = datetime.utcnow()
    run.stato = stato
    run.messaggio = messaggio
    run.nuovi_sondaggi = n
    db.add(run)
    db.commit()


def _sondaggio_gia_presente(db: Session, pollster_id: int, data_rilevazione, committente: str | None) -> bool:
    query = db.query(Poll).filter(
        Poll.pollster_id == pollster_id,
        Poll.data_rilevazione == data_rilevazione,
    )
    # committente NULL richiede IS NULL, non "= NULL"
    query = query.filter(Poll.committente.is_(None)) if committente is None else query.filter(
        Poll.committente == committente
    )
    return db.query(query.exists()).scalar()


def _importa_sondaggi_pollster(
    db: Session, pollster: Pollster, mappa_alias: dict[str, str]
) -> tuple[int, set[str]]:
    """Esegue il crawler di un istituto e persiste i sondaggi nuovi.

    Restituisce (numero di sondaggi nuovi importati, alias non
    riconosciuti incontrati). Un alias sconosciuto NON blocca l'intero
    sondaggio: i partiti riconosciuti vengono comunque salvati, quelli
    sconosciuti vengono segnalati nel log della run perché l'admin li
    mappi in party_aliases (mai indovinati automaticamente).
    """
    crawler_cls = REGISTRO_CRAWLER.get(pollster.slug)
    if crawler_cls is None:
        logger.warning("Nessun crawler registrato per il pollster slug=%s", pollster.slug)
        return 0, set()

    record_grezzi = crawler_cls().run()

    alias_sconosciuti: set[str] = set()
    n_nuovi = 0

    for record in record_grezzi:
        if _sondaggio_gia_presente(db, pollster.id, record.data_rilevazione, record.committente):
            continue

        poll = Poll(
            pollster_id=pollster.id,
            data_rilevazione=record.data_rilevazione,
            data_pubblicazione=record.data_pubblicazione,
            committente=record.committente,
            campione=record.campione,
            metodo=record.metodo,
            fonte=record.fonte,
            url=record.url,
            note=record.note,
            raw_payload=record.raw_payload,
            stato="attivo",
            inserito_da="crawler",
        )

        almeno_un_risultato = False
        for risultato_grezzo in record.risultati:
            try:
                sigla = normalizza_partito(risultato_grezzo.nome_partito_raw, mappa_alias)
            except UnknownPartyAliasError:
                alias_sconosciuti.add(risultato_grezzo.nome_partito_raw)
                continue

            partito = db.query(Party).filter(Party.sigla == sigla).first()
            if partito is None:
                alias_sconosciuti.add(f"{risultato_grezzo.nome_partito_raw} (-> {sigla}, partito assente)")
                continue

            poll.risultati.append(
                PollResult(party_id=partito.id, percentuale=risultato_grezzo.percentuale)
            )
            almeno_un_risultato = True

        if not almeno_un_risultato:
            # Un sondaggio senza nessun risultato normalizzabile non ha
            # senso da persistere: verrebbe mostrato vuoto in dashboard.
            continue

        db.add(poll)
        n_nuovi += 1

    db.commit()
    return n_nuovi, alias_sconosciuti


def job_controlla_nuovi_sondaggi() -> int:
    """Esegue tutti i crawler attivi e importa i nuovi sondaggi trovati.

    Per ogni pollster attivo con un crawler registrato: esegue il
    crawler, normalizza i nomi partito tramite party_aliases, deduplica
    su (pollster_id, data_rilevazione, committente) e persiste i
    sondaggi nuovi. Registra una run per-istituto in crawler_runs.
    Restituisce il totale di sondaggi nuovi importati su tutti gli istituti.
    """
    db = SessionLocal()
    totale_nuovi = 0
    try:
        mappa_alias = carica_mappa_alias(db)
        pollsters = db.query(Pollster).filter(Pollster.attivo.is_(True)).all()

        for pollster in pollsters:
            run = _apri_run(db, "crawler", pollster_id=pollster.id)
            try:
                n_nuovi, alias_sconosciuti = _importa_sondaggi_pollster(db, pollster, mappa_alias)
                totale_nuovi += n_nuovi
                messaggio = "OK"
                if alias_sconosciuti:
                    messaggio = (
                        "Importato con alias non riconosciuti (da mappare in party_aliases): "
                        + ", ".join(sorted(alias_sconosciuti))
                    )
                _chiudi_run(db, run, stato="ok", messaggio=messaggio, n=n_nuovi)
                logger.info(
                    "Crawler %s: %d nuovi sondaggi (%s)", pollster.slug, n_nuovi, messaggio
                )
            except Exception as exc:  # noqa: BLE001 - isolare il fallimento di un istituto dagli altri
                db.rollback()
                _chiudi_run(db, run, stato="errore", messaggio=str(exc))
                logger.exception("Crawler %s fallito", pollster.slug)

        return totale_nuovi
    finally:
        db.close()


def job_ricalcola_aggregati(oggi: date | None = None) -> int:
    """Ricalcola la tabella `aggregate` per tutti i partiti attivi.

    Per ogni partito attivo carica i sondaggi validi (stato='attivo')
    degli ultimi FINESTRA_STORICO_GIORNI giorni, calcola media/media
    pesata/trend con `services.aggregation` e fa upsert della riga del
    giorno in `aggregate`. Restituisce il numero di partiti processati.
    """
    oggi = oggi or date.today()
    db = SessionLocal()
    run = _apri_run(db, "aggregation")
    n_processati = 0
    try:
        soglia_storico = oggi - timedelta(days=FINESTRA_STORICO_GIORNI)

        partiti = db.query(Party).filter(Party.attivo.is_(True)).all()
        for partito in partiti:
            righe = (
                db.query(
                    PollResult.percentuale,
                    Poll.data_rilevazione,
                    Poll.campione,
                    Pollster.affidabilita,
                )
                .join(Poll, PollResult.poll_id == Poll.id)
                .join(Pollster, Poll.pollster_id == Pollster.id)
                .filter(PollResult.party_id == partito.id)
                .filter(Poll.stato == "attivo")
                .filter(Poll.data_rilevazione >= soglia_storico)
                .filter(Poll.data_rilevazione <= oggi)
                .all()
            )

            punti = [
                PuntoSondaggio(
                    data_rilevazione=data_rilevazione,
                    percentuale=float(percentuale),
                    campione=campione,
                    # affidabilita è in scala 0-100; un istituto non ancora
                    # valutato (NULL) parte da piena fiducia (1.0), corretta
                    # al ribasso solo dopo il primo ricalcolo settimanale.
                    affidabilita_istituto=(
                        float(affidabilita) / 100 if affidabilita is not None else 1.0
                    ),
                )
                for percentuale, data_rilevazione, campione, affidabilita in righe
            ]

            valori = calcola_aggregato_giornaliero(punti, oggi)

            aggregato_precedente = (
                db.query(Aggregate)
                .filter(Aggregate.party_id == partito.id, Aggregate.data == oggi - timedelta(days=1))
                .first()
            )
            variazione = None
            if (
                aggregato_precedente is not None
                and aggregato_precedente.media_pesata is not None
                and valori["media_pesata"] is not None
            ):
                variazione = round(
                    valori["media_pesata"] - float(aggregato_precedente.media_pesata), 2
                )

            riga_esistente = (
                db.query(Aggregate)
                .filter(Aggregate.party_id == partito.id, Aggregate.data == oggi)
                .first()
            )
            if riga_esistente is None:
                riga_esistente = Aggregate(party_id=partito.id, data=oggi)

            riga_esistente.media = valori["media"]
            riga_esistente.media_pesata = valori["media_pesata"]
            riga_esistente.trend7 = valori["trend7"]
            riga_esistente.trend30 = valori["trend30"]
            riga_esistente.trend90 = valori["trend90"]
            riga_esistente.variazione = variazione
            riga_esistente.n_sondaggi = valori["n_sondaggi"]

            db.add(riga_esistente)
            n_processati += 1

        db.commit()
        _chiudi_run(db, run, stato="ok", messaggio="Ricalcolo completato", n=n_processati)
        logger.info("Job notturno: ricalcolati %d aggregati per il %s", n_processati, oggi)
        return n_processati
    except Exception as exc:  # noqa: BLE001 - vogliamo loggare qualunque errore e rilanciare
        db.rollback()
        _chiudi_run(db, run, stato="errore", messaggio=str(exc))
        logger.exception("Job notturno: ricalcolo aggregati fallito")
        raise
    finally:
        db.close()


def job_ricalcola_affidabilita() -> None:
    """Ricalcola affidabilita/bias per ogni istituto.

    TODO: delegare a services.reliability.ricalcola_affidabilita_istituti
    """
    logger.info("Job settimanale: ricalcolo affidabilità istituti (da implementare)")
