#!/usr/bin/env python3
"""Backfill una tantum: intero storico del registro nazionale dei
sondaggi politico-elettorali (legge 28/2000), nella versione già
liberata e strutturata da Ruggero Marino Lazzaroni — vedi
pollhub/crawler/registro_nazionale_sondaggi.py per il perché di questa
fonte e il confronto con le altre già usate in questo progetto.

A differenza degli altri backfill (seed_elezione_2022.py,
seed_youtrend_supermedia.py) questa fonte copre TUTTI gli istituti in
un solo CSV, non un istituto alla volta: gli istituti già noti
(schema.sql) vengono riconosciuti e i loro sondaggi si aggiungono allo
storico già raccolto dal crawler Wikipedia; gli istituti mai visti
prima vengono censiti automaticamente come nuovo Pollster.

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/seed_registro_nazionale.py

Idempotente: rieseguibile senza creare duplicati (dedup su
pollster+data_rilevazione+committente, identico agli altri crawler).
Il CSV sorgente copre dal 2012 ad oggi (oltre 1000 righe): lo script fa
un commit ogni 20 sondaggi importati, quindi un'interruzione a metà
strada non fa perdere il lavoro già fatto.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.scheduler.jobs import importa_registro_nazionale  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger("seed_registro_nazionale")


def main() -> int:
    db = SessionLocal()
    try:
        logger.info("Scarico ed importo l'intero storico del registro nazionale sondaggi...")
        n_importati, n_scartati, alias_sconosciuti = importa_registro_nazionale(db, piu_recente_di=None)

        if alias_sconosciuti:
            logger.info(
                "Colonne/partiti ignorati (nessun partito corrispondente nel dataset attuale, "
                "es. liste storiche non più attive): %s",
                ", ".join(sorted(alias_sconosciuti)),
            )

        logger.info(
            "Fatto. Importati: %d | scartati (nessun partito riconosciuto): %d",
            n_importati, n_scartati,
        )
        logger.info("Ora esegui: python scripts/run_job.py aggregation")
        return 0
    except Exception:
        db.rollback()
        logger.exception("Seed registro nazionale fallito")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
