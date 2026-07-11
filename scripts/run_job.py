#!/usr/bin/env python3
"""CLI per lanciare un singolo job da cron (sez. 9 del documento
requisiti), pensato per hosting condiviso dove NON conviene tenere
APScheduler in un processo sempre attivo (Passenger può killare/riciclare
i processi idle in qualunque momento, quindi uno scheduler in-process
rischia di semplicemente non girare mai).

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/run_job.py crawler
    python scripts/run_job.py aggregation
    python scripts/run_job.py reliability

Esempi di crontab (cPanel > Cron Jobs), assumendo il virtualenv creato
da "Setup Python App" in /home/UTENTE/virtualenv/pollytico/3.12:

    0 * * * *   /home/UTENTE/virtualenv/pollytico/3.12/bin/python \
                /home/UTENTE/pollytico/scripts/run_job.py crawler \
                >> /home/UTENTE/logs/pollhub_crawler.log 2>&1

    0 3 * * *   ... run_job.py aggregation >> .../pollhub_aggregation.log 2>&1

    0 4 * * 0   ... run_job.py reliability >> .../pollhub_reliability.log 2>&1
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pollhub.scheduler.jobs import (  # noqa: E402
    job_controlla_nuovi_sondaggi,
    job_ricalcola_affidabilita,
    job_ricalcola_aggregati,
)

JOB_DISPONIBILI = {
    "crawler": job_controlla_nuovi_sondaggi,
    "aggregation": job_ricalcola_aggregati,
    "reliability": job_ricalcola_affidabilita,
}


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if len(sys.argv) != 2 or sys.argv[1] not in JOB_DISPONIBILI:
        nomi = ", ".join(JOB_DISPONIBILI)
        print(f"Uso: python scripts/run_job.py <{nomi}>", file=sys.stderr)
        return 1

    job = JOB_DISPONIBILI[sys.argv[1]]
    try:
        risultato = job()
        print(f"Job '{sys.argv[1]}' completato: {risultato}")
        return 0
    except Exception:  # noqa: BLE001 - vogliamo un log completo e un exit code non zero per il cron
        logging.exception("Job '%s' fallito", sys.argv[1])
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
