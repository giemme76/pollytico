#!/usr/bin/env python3
"""Backfill una tantum: popola indecisi/affluenza sui sondaggi Demopolis
del registro nazionale già importati PRIMA che questi due campi
esistessero in `polls` (vedi pollhub/models/poll.py e
pollhub/crawler/registro_nazionale_sondaggi.py per il perché di questa
colonna e perché è limitata a Demopolis).

Serve solo se avevi già importato sondaggi Demopolis prima di questo
aggiornamento: il job schedulato normale (run_job.py crawler) popola
già questi campi da solo per ogni sondaggio nuovo, non serve rilanciare
questo script periodicamente.

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/backfill_indecisi_affluenza.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.scheduler.jobs import backfill_indecisi_affluenza  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger("backfill_indecisi_affluenza")


def main() -> int:
    db = SessionLocal()
    try:
        n = backfill_indecisi_affluenza(db)
        logger.info("Fatto. Sondaggi aggiornati con indecisi/affluenza: %d", n)
        return 0
    except Exception:
        db.rollback()
        logger.exception("Backfill indecisi/affluenza fallito")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
