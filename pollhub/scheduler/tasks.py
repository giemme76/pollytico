"""Configurazione APScheduler: registra i job con la cadenza definita
nel documento requisiti (sez. 9)."""

from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler

from .jobs import (
    job_controlla_nuovi_sondaggi,
    job_ricalcola_affidabilita,
    job_ricalcola_aggregati,
)


def crea_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="Europe/Rome")

    scheduler.add_job(
        job_controlla_nuovi_sondaggi,
        trigger="cron",
        minute=0,
        id="controlla_nuovi_sondaggi",
        replace_existing=True,
    )
    scheduler.add_job(
        job_ricalcola_aggregati,
        trigger="cron",
        hour=3,
        minute=0,
        id="ricalcola_aggregati",
        replace_existing=True,
    )
    scheduler.add_job(
        job_ricalcola_affidabilita,
        trigger="cron",
        day_of_week="sun",
        hour=4,
        minute=0,
        id="ricalcola_affidabilita",
        replace_existing=True,
    )
    return scheduler
