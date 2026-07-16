#!/usr/bin/env python3
"""Backfill una tantum: risultati reali delle elezioni politiche 2022 e
gli ultimi sondaggi pre-elettorali di ciascun istituto, necessari perché
`job_ricalcola_affidabilita` (sez. 9 del documento requisiti) abbia
qualcosa da confrontare.

Perché serve uno script separato invece di aspettare i crawler normali:
i crawler in produzione leggono SOLO la pagina Wikipedia "Opinion
polling for the NEXT Italian general election" (sondaggi per la
prossima tornata), che per definizione non contiene sondaggi precedenti
al 25 settembre 2022. I dati storici vivono su una pagina Wikipedia
diversa, "Opinion polling for the 2022 Italian general election", con
la stessa struttura di tabella (wikitable): questo script riusa lo
stesso parser condiviso (`wikipedia_source.estrai_sondaggi_istituto`)
puntato lì, invece di trascrivere a mano i numeri (rischio concreto di
disallineare le colonne su una tabella con celle vuote non uniformi tra
un istituto e l'altro).

Semplificazioni dichiarate (dati reali, non inventati, ma con scelte di
mappatura esplicite):
- Il risultato reale 2022 della lista congiunta "Azione – Italia Viva"
  viene attribuito per intero al partito AZIONE; IV non ha un proprio
  dato per QUESTA elezione, dato che nel 2022 le due liste correvano
  insieme sotto un unico simbolo (si sono ripresentate separate solo
  dal 2023 in poi, quando i sondaggi normali le trattano già come
  partiti distinti).
- FN (Futuro Nazionale) non esisteva nel 2022: nessuna riga per FN.
- Liste minori senza un partito corrispondente nel dataset attuale
  (Italexit, Civic Commitment, Unione Popolare) vengono ignorate durante
  il backfill dei sondaggi, non inventate: compaiono nel log come
  "colonne ignorate".
- seggi_senato resta NULL: la fonte usata riporta seggi Senato solo
  aggregati per coalizione, non per singola lista.

Fonte dei risultati elettorali: pagina Wikipedia "2022 Italian general
election", tabella risultati Camera dei Deputati (dati Ministero
dell'Interno). Fonte dei sondaggi storici: pagina Wikipedia "Opinion
polling for the 2022 Italian general election".

Uso (dalla directory dell'app, con il virtualenv attivo, sullo stesso
terminale/hosting da cui gira normalmente scripts/run_job.py — richiede
accesso a internet in uscita verso Wikipedia):

    python scripts/seed_elezione_2022.py

Idempotente: rieseguibile senza creare duplicati (upsert su elections/
election_results/party_aliases, dedup su polls identico al crawler
normale, su pollster+data_rilevazione+committente).
"""

from __future__ import annotations

import logging
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import requests  # noqa: E402

from pollhub.crawler import REGISTRO_CRAWLER  # noqa: E402
from pollhub.crawler.wikipedia_source import estrai_sondaggi_istituto  # noqa: E402
from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.models.election import Election, ElectionResult  # noqa: E402
from pollhub.models.party import Party, PartyAlias  # noqa: E402
from pollhub.models.poll import Poll, PollResult  # noqa: E402
from pollhub.models.pollster import Pollster  # noqa: E402
from pollhub.scheduler.jobs import _sondaggio_gia_presente  # noqa: E402
from pollhub.services.normalization import (  # noqa: E402
    UnknownPartyAliasError,
    carica_mappa_alias,
    normalizza_partito,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger("seed_elezione_2022")

URL_STORICO = "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2022_Italian_general_election"

DATA_ELEZIONE = date(2022, 9, 25)
# Stessa finestra usata da job_ricalcola_affidabilita (pollhub/scheduler/jobs.py)
# per considerare un sondaggio "l'ultima previsione prima del voto".
FINESTRA_GIORNI_PRE_ELEZIONE = 21

# Risultati ufficiali definitivi Camera dei Deputati, parte proporzionale.
# sigla -> (percentuale, seggi_camera)
RISULTATI_2022: dict[str, tuple[float, int | None]] = {
    "FDI": (25.98, 69),
    "PD": (19.04, 57),
    "M5S": (15.43, 41),
    "LEGA": (8.79, 23),
    "FI": (8.11, 22),
    "AZIONE": (7.78, 21),  # lista congiunta Azione-Italia Viva, vedi docstring
    "AVS": (3.64, 11),
    "+EU": (2.83, 0),
    "NM": (0.91, 0),
    "SCN": (0.76, 0),
}

# Alias mancante: la tabella storica usa l'intestazione di colonna
# "A–IV" (en dash) per la lista congiunta Azione-Italia Viva, non
# presente tra gli alias già seedati in schema.sql.
ALIAS_MANCANTI = [
    ("AZIONE", "A–IV"),
    ("AZIONE", "A-IV"),  # variante con trattino normale, per sicurezza
]


def _assicura_alias(db) -> None:
    for sigla, alias in ALIAS_MANCANTI:
        partito = db.query(Party).filter(Party.sigla == sigla).first()
        if partito is None:
            continue
        esiste = (
            db.query(PartyAlias)
            .filter(PartyAlias.party_id == partito.id, PartyAlias.alias == alias)
            .first()
        )
        if esiste is None:
            db.add(PartyAlias(party_id=partito.id, alias=alias, fonte="seed_elezione_2022"))
    db.commit()


def _seed_elezione(db) -> Election:
    elezione = db.query(Election).filter(Election.nome == "Elezioni politiche 2022").first()
    if elezione is None:
        elezione = Election(
            nome="Elezioni politiche 2022",
            data=DATA_ELEZIONE,
            tipo="politiche",
            legge_elettorale="rosatellum_bis",
        )
        db.add(elezione)
        db.commit()
        db.refresh(elezione)
        logger.info("Creata elezione '%s' (id=%s)", elezione.nome, elezione.id)
    else:
        logger.info("Elezione '%s' già presente (id=%s)", elezione.nome, elezione.id)

    n_scritti = 0
    for sigla, (percentuale, seggi_camera) in RISULTATI_2022.items():
        partito = db.query(Party).filter(Party.sigla == sigla).first()
        if partito is None:
            logger.warning("Partito %s non trovato in DB, salto il risultato elettorale", sigla)
            continue

        riga = (
            db.query(ElectionResult)
            .filter(ElectionResult.election_id == elezione.id, ElectionResult.party_id == partito.id)
            .first()
        )
        if riga is None:
            riga = ElectionResult(election_id=elezione.id, party_id=partito.id)

        riga.percentuale = percentuale
        riga.seggi_camera = seggi_camera
        db.add(riga)
        n_scritti += 1

    db.commit()
    logger.info("Risultati elettorali 2022 inseriti/aggiornati per %d partiti", n_scritti)
    return elezione


def _backfill_sondaggi(db) -> int:
    logger.info("Scarico la tabella storica dei sondaggi 2022 da Wikipedia...")
    resp = requests.get(
        URL_STORICO,
        headers={"User-Agent": "PollHubItalia/0.1 (+https://github.com/pollhub)"},
        timeout=30,
    )
    resp.raise_for_status()
    html = resp.text

    soglia_inizio = DATA_ELEZIONE - timedelta(days=FINESTRA_GIORNI_PRE_ELEZIONE)
    mappa_alias = carica_mappa_alias(db)

    pollsters = db.query(Pollster).all()
    n_importati = 0
    alias_sconosciuti_totali: set[str] = set()
    # `SessionLocal` ha autoflush=False (vedi db/session.py) e qui
    # committiamo solo alla fine: _sondaggio_gia_presente (query sul DB)
    # non vedrebbe i sondaggi appena aggiunti in QUESTA esecuzione, quindi
    # lo stesso sondaggio pubblicato su più tabelle della pagina storica
    # (es. "Party vote" e "Coalition vote" hanno entrambe intestazione
    # "Polling firm") finirebbe importato due volte. Teniamo traccia in
    # memoria di cosa abbiamo già aggiunto in questo run.
    gia_aggiunti_in_questo_run: set[tuple[int, object, str | None]] = set()

    for pollster in pollsters:
        crawler_cls = REGISTRO_CRAWLER.get(pollster.slug)
        if crawler_cls is None:
            continue
        # Riusa le stesse varianti di nome già definite nei crawler per
        # istituto (crawler/*.py): evita di duplicare la lista qui.
        nomi_istituto = crawler_cls.nomi_istituto

        # anno_default=2022: questa pagina storica (a differenza di quella
        # "per la prossima elezione") non ripete l'anno negli heading, quindi
        # senza questo il parser condiviso userebbe l'anno corrente come
        # fallback, etichettando male tutti i sondaggi (vedi wikipedia_source.py).
        record_grezzi = estrai_sondaggi_istituto(
            html, pollster.slug, nomi_istituto, anno_default=DATA_ELEZIONE.year
        )
        record_grezzi = [
            r for r in record_grezzi if soglia_inizio <= r.data_rilevazione <= DATA_ELEZIONE
        ]

        for record in record_grezzi:
            chiave_dedup = (pollster.id, record.data_rilevazione, record.committente)
            if chiave_dedup in gia_aggiunti_in_questo_run:
                continue
            if _sondaggio_gia_presente(db, pollster.id, record.data_rilevazione, record.committente):
                continue
            gia_aggiunti_in_questo_run.add(chiave_dedup)

            poll = Poll(
                pollster_id=pollster.id,
                data_rilevazione=record.data_rilevazione,
                data_pubblicazione=record.data_pubblicazione,
                committente=record.committente,
                campione=record.campione,
                metodo=record.metodo,
                fonte="Wikipedia: Opinion polling for the 2022 Italian general election (backfill storico)",
                url=URL_STORICO,
                note="Backfill storico per calibrare l'affidabilità degli istituti sull'elezione 2022.",
                raw_payload=record.raw_payload,
                stato="attivo",
                inserito_da="backfill_storico",
            )

            almeno_un_risultato = False
            for risultato_grezzo in record.risultati:
                try:
                    sigla = normalizza_partito(risultato_grezzo.nome_partito_raw, mappa_alias)
                except UnknownPartyAliasError:
                    alias_sconosciuti_totali.add(risultato_grezzo.nome_partito_raw)
                    continue

                partito = db.query(Party).filter(Party.sigla == sigla).first()
                if partito is None:
                    continue

                poll.risultati.append(
                    PollResult(party_id=partito.id, percentuale=risultato_grezzo.percentuale)
                )
                almeno_un_risultato = True

            if not almeno_un_risultato:
                continue

            db.add(poll)
            n_importati += 1
            logger.info(
                "Importato sondaggio storico %s del %s", pollster.nome, record.data_rilevazione
            )

    db.commit()

    if alias_sconosciuti_totali:
        logger.info(
            "Colonne ignorate (nessun partito corrispondente nel dataset attuale, atteso per "
            "liste minori come Italexit/IC/UP): %s",
            ", ".join(sorted(alias_sconosciuti_totali)),
        )

    return n_importati


def main() -> int:
    db = SessionLocal()
    try:
        _assicura_alias(db)
        _seed_elezione(db)
        n_importati = _backfill_sondaggi(db)
        logger.info("Fatto. Sondaggi storici importati: %d", n_importati)
        logger.info("Ora esegui: python scripts/run_job.py reliability")
        return 0
    except Exception:
        db.rollback()
        logger.exception("Seed elezione 2022 fallito")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
