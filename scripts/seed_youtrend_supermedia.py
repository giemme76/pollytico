#!/usr/bin/env python3
"""Backfill una tantum: archivio storico recente della Supermedia
YouTrend/AGI (https://www.youtrend.it/category/supermedia/).

L'archivio completo risale al 2018: molto oltre quanto serve alla
dashboard (finestra di 400 giorni). Lo script si ferma da solo agli
articoli più vecchi di GIORNI_INDIETRO_BACKFILL, guardando la data
nell'URL prima ancora di scaricare la pagina.

Perché serve: i crawler normali (Wikipedia) si sono fermati a dic. 2024
sulla pagina "per la prossima elezione" (aggiornata dalla community con
ritardo). La Supermedia è invece pubblicata da YouTrend ogni 1-2
settimane ed è tuttora aggiornata: questo script importa tutto
l'archivio disponibile una volta sola, così che:
1. la dashboard (finestra di 400 giorni, FINESTRA_STORICO_GIORNI in
   pollhub/scheduler/jobs.py) abbia subito dati recenti da mostrare;
2. il crawler schedulato normale (pollhub/crawler/youtrend_supermedia.py,
   che controlla solo la prima pagina dell'archivio ad ogni esecuzione)
   parta da un archivio già popolato invece che da zero.

Il parser (pollhub/crawler/youtrend_supermedia.py) legge testo in prosa,
non una tabella: alcuni articoli più vecchi possono avere una struttura
di frase diversa da quella usata in fase di sviluppo e venire scartati
dalla soglia di sicurezza (`_SOGLIA_MINIMA_PARTITI`). È previsto e
riportato nel log finale come "articoli scartati" — meglio perdere
qualche settimana vecchia che importare dati incompleti senza accorgersene.

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/seed_youtrend_supermedia.py

Idempotente: rieseguibile senza creare duplicati (dedup su
pollster+data_rilevazione+committente, identico al crawler normale).
Può metterci alcuni minuti: scarica un articolo alla volta, senza
concorrenza, per non sovraccaricare il sito sorgente.
"""

from __future__ import annotations

import logging
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pollhub.crawler.youtrend_supermedia import (  # noqa: E402
    elenca_tutti_url_articoli,
    estrai_record_da_url,
)
from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.models.party import Party  # noqa: E402
from pollhub.models.poll import Poll, PollResult  # noqa: E402
from pollhub.models.pollster import Pollster  # noqa: E402
from pollhub.scheduler.jobs import _sondaggio_gia_presente  # noqa: E402
from pollhub.services.normalization import (  # noqa: E402
    UnknownPartyAliasError,
    carica_mappa_alias,
    normalizza_partito,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger("seed_youtrend_supermedia")

SLUG_POLLSTER = "youtrend_supermedia"
PAUSA_TRA_RICHIESTE_SECONDI = 0.5

# L'archivio della Supermedia risale al 2018: molto oltre quanto serve
# (FINESTRA_STORICO_GIORNI in pollhub/scheduler/jobs.py è di 400 giorni).
# Ci fermiamo un po' più indietro di quella soglia, non esattamente
# uguale, per avere margine su affidabilità/serie storiche future senza
# scaricare anni di articoli inutili ad ogni run.
GIORNI_INDIETRO_BACKFILL = 450

# Ogni quanti sondaggi importati fare un commit intermedio: uno script
# che scarica e fa il parsing di decine di articoli uno alla volta può
# volerci qualche minuto. Committare solo alla fine significa che
# un'interruzione (Ctrl+C, timeout SSH, ...) a metà strada butta via
# tutto il lavoro già fatto. Con un commit ogni 5 sondaggi, interrompere
# lo script è sicuro: si riparte da dove si era arrivati (il dedup
# rende il rieseguire idempotente).
COMMIT_OGNI_N_SONDAGGI = 5


def main() -> int:
    db = SessionLocal()
    try:
        pollster = db.query(Pollster).filter(Pollster.slug == SLUG_POLLSTER).first()
        if pollster is None:
            logger.error(
                "Pollster '%s' non trovato in DB. Esegui prima la INSERT INTO pollsters "
                "aggiunta in schema.sql (o applicala manualmente) prima di lanciare questo script.",
                SLUG_POLLSTER,
            )
            return 1

        soglia_data = date.today() - timedelta(days=GIORNI_INDIETRO_BACKFILL)
        logger.info(
            "Recupero l'elenco degli articoli Supermedia più recenti di %s (%d giorni)...",
            soglia_data, GIORNI_INDIETRO_BACKFILL,
        )
        url_articoli = elenca_tutti_url_articoli(piu_recente_di=soglia_data)
        logger.info("Trovati %d articoli nell'intervallo considerato.", len(url_articoli))

        mappa_alias = carica_mappa_alias(db)
        # Vedi seed_elezione_2022.py per la stessa spiegazione: SessionLocal
        # ha autoflush=False, quindi _sondaggio_gia_presente (query sul DB)
        # non vede gli insert già fatti in QUESTA esecuzione.
        gia_aggiunti_in_questo_run: set[tuple[int, object, str | None]] = set()

        n_importati = 0
        n_scartati_formato = 0
        n_gia_presenti = 0
        alias_sconosciuti_totali: set[str] = set()

        for url in url_articoli:
            try:
                record = estrai_record_da_url(url, SLUG_POLLSTER)
            except Exception:
                logger.exception("Errore scaricando/parsando %s, salto", url)
                continue
            finally:
                time.sleep(PAUSA_TRA_RICHIESTE_SECONDI)

            if record is None:
                n_scartati_formato += 1
                logger.warning("Articolo scartato (formato non riconosciuto): %s", url)
                continue

            chiave_dedup = (pollster.id, record.data_rilevazione, record.committente)
            if chiave_dedup in gia_aggiunti_in_questo_run:
                continue
            if _sondaggio_gia_presente(db, pollster.id, record.data_rilevazione, record.committente):
                n_gia_presenti += 1
                continue
            gia_aggiunti_in_questo_run.add(chiave_dedup)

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
                inserito_da="backfill_supermedia",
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
            logger.info("Importata Supermedia del %s", record.data_rilevazione)

            if n_importati % COMMIT_OGNI_N_SONDAGGI == 0:
                db.commit()
                logger.info("Commit intermedio dopo %d sondaggi importati.", n_importati)

        db.commit()

        if alias_sconosciuti_totali:
            logger.info(
                "Colonne ignorate (nessun partito corrispondente nel dataset attuale, es. "
                "liste minori appena entrate in Supermedia): %s",
                ", ".join(sorted(alias_sconosciuti_totali)),
            )

        logger.info(
            "Fatto. Importati: %d | già presenti: %d | scartati per formato: %d | totale articoli: %d",
            n_importati,
            n_gia_presenti,
            n_scartati_formato,
            len(url_articoli),
        )
        logger.info("Ora esegui: python scripts/run_job.py aggregation")
        return 0
    except Exception:
        db.rollback()
        logger.exception("Seed Supermedia YouTrend fallito")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
