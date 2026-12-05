#!/usr/bin/env python3
"""Importa dal registro ufficiale i soli sondaggi che superano i controlli.

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/importa_registro.py              # PROVA: non scrive
    python scripts/importa_registro.py --scrivi     # inserisce nel database

Legge gli ultimi 14 giorni (--dal per andare piu' indietro). Da cron, una
volta al giorno, con --scrivi.

Dopo la scrittura ricalcola le medie di oggi. Rieseguibile senza duplicati.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pollhub.crawler.registro_ufficiale_client import RegistroClient  # noqa: E402
from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.scheduler.jobs import job_ricalcola_aggregati  # noqa: E402
from pollhub.services.importa_registro import data_di_partenza, importa_dal_registro  # noqa: E402

def main() -> int:
    p = argparse.ArgumentParser(description="Importa i sondaggi OK dal registro ufficiale.")
    p.add_argument("--dal", type=date.fromisoformat, default=data_di_partenza(date.today()),
                   help="AAAA-MM-GG (predefinito: ultimi 14 giorni)")
    p.add_argument("--scrivi", action="store_true", help="inserisce davvero (senza, e' una prova)")
    args = p.parse_args()

    db = SessionLocal()
    try:
        voci = importa_dal_registro(db, RegistroClient(), dal=args.dal, scrivi=args.scrivi)
    finally:
        db.close()

    for v in voci:
        if v.esito not in ("importato", "doppione", "gia_presente", "vicino_a_manuale", "errore"):
            continue
        valori = " ".join(f"{s}={x:g}" for s, x in v.valori.items())
        print(f"{v.data:%d/%m} | {v.realizzatore[:22]:<22} | {v.esito.upper():<16} | {valori} {v.dettaglio}")

    print("\n=== RIEPILOGO" + ("" if args.scrivi else " (PROVA: niente scritto)") + " ===")
    for chiave, n in sorted(Counter(v.esito for v in voci).items()):
        print(f"{chiave:>24}: {n}")

    if args.scrivi and any(v.esito == "importato" for v in voci):
        job_ricalcola_aggregati()
        print("Medie ricalcolate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
