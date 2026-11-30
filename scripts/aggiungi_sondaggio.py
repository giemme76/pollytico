#!/usr/bin/env python3
"""Aggiunge a mano un sondaggio (quando la fonte automatica è ferma).

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/aggiungi_sondaggio.py --istituto SWG --data 2026-11-17 \\
        --committente La7 \\
        --percentuali "FDI=28.5 PD=20.9 M5S=12.4 FI=7.3 AVS=6.2 LEGA=5.7 FN=5.5 AZ=3.1 IV=2.2 +EU=1.2"

Le sigle sono quelle dei partiti nel database (FDI, PD, M5S, ...); anche
gli alias noti funzionano. Opzionali: --campione, --indecisi, --affluenza,
--url. Rieseguibile senza duplicati. Dopo gli inserimenti ricalcola le medie:

    python scripts/run_job.py aggregation
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.services.manual_poll import (  # noqa: E402
    InserimentoManualeError,
    inserisci_sondaggio_manuale,
    parse_percentuali,
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Aggiunge a mano un sondaggio.")
    p.add_argument("--istituto", required=True, help="es. SWG, Only Numbers, Piepoli")
    p.add_argument("--data", required=True, type=date.fromisoformat, help="data rilevazione, AAAA-MM-GG")
    p.add_argument("--percentuali", required=True, help='es. "FDI=28.5 PD=20.9 M5S=12.4"')
    p.add_argument("--committente")
    p.add_argument("--campione", type=int)
    p.add_argument("--indecisi", type=float)
    p.add_argument("--affluenza", type=float)
    p.add_argument("--url")
    args = p.parse_args(argv)

    db = SessionLocal()
    try:
        esito = inserisci_sondaggio_manuale(
            db,
            istituto=args.istituto,
            data=args.data,
            percentuali=parse_percentuali(args.percentuali),
            committente=args.committente,
            campione=args.campione,
            indecisi=args.indecisi,
            affluenza=args.affluenza,
            url=args.url,
        )
    except InserimentoManualeError as exc:
        db.rollback()
        print(f"Errore: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()

    if esito.inserito:
        print(f"OK: {args.istituto} {args.data} inserito ({esito.n_risultati} partiti). "
              "Ora esegui: python scripts/run_job.py aggregation")
        return 0
    print(f"Nessuna modifica: {esito.motivo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
