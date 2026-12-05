#!/usr/bin/env python3
"""Replay del parser a regole sul registro ufficiale (SOLA LETTURA).

Scarica dal registro i sondaggi inseriti dalla data indicata in poi,
legge i PDF con il parser a regole e, per ognuno, stampa l'esito e lo
confronta con quanto gia' presente nel database (dove c'e'): serve a
verificare che il parser dia gli stessi valori del dataset attuale prima
di usarlo al suo posto. NON scrive nel database.

Uso (dalla directory dell'app, con il virtualenv attivo):

    python scripts/replay_registro.py --dal 2026-11-01 --max 60

Le richieste sono distanziate (circa 1,5 s ciascuna, 2 per sondaggio):
60 sondaggi richiedono circa 3 minuti.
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

from pollhub.crawler.registro_ufficiale_client import (  # noqa: E402
    RegistroClient,
    RegistroError,
    e_nazionale,
    testo_da_pdf,
)
from pollhub.crawler.registro_ufficiale_parser import analizza_pdf  # noqa: E402
from pollhub.db.session import SessionLocal  # noqa: E402
from pollhub.models.party import Party  # noqa: E402
from pollhub.models.poll import Poll, PollResult  # noqa: E402
from pollhub.models.pollster import Pollster  # noqa: E402
from pollhub.scheduler.jobs import _normalizza_nome_istituto  # noqa: E402

TOLLERANZA = 0.05


def valori_in_db(db, realizzatore: str, giorno: date) -> dict[str, float] | None:
    """{sigla: %} del sondaggio gia' in DB per quell'istituto e quel giorno."""
    norm = _normalizza_nome_istituto(realizzatore)
    for pollster in db.query(Pollster).all():
        if pollster.slug.replace("_", "") in norm or _normalizza_nome_istituto(pollster.nome) in norm:
            poll = (
                db.query(Poll)
                .filter(Poll.pollster_id == pollster.id, Poll.data_rilevazione == giorno, Poll.stato == "attivo")
                .first()
            )
            if poll is None:
                continue
            righe = (
                db.query(Party.sigla, PollResult.percentuale)
                .join(PollResult, PollResult.party_id == Party.id)
                .filter(PollResult.poll_id == poll.id)
                .all()
            )
            return {sigla: float(p) for sigla, p in righe}
    return None


def confronta(parsed: dict[str, float], db_vals: dict[str, float]) -> list[str]:
    diffs = []
    for sigla in sorted(set(parsed) | set(db_vals)):
        a, b = parsed.get(sigla), db_vals.get(sigla)
        if a is None:
            diffs.append(f"{sigla}: solo in DB ({b})")
        elif b is None:
            diffs.append(f"{sigla}: solo nel PDF ({a})")
        elif abs(a - b) > TOLLERANZA:
            diffs.append(f"{sigla}: PDF {a} / DB {b}")
    return diffs


def main() -> int:
    p = argparse.ArgumentParser(description="Replay del parser sul registro ufficiale (sola lettura).")
    p.add_argument("--dal", required=True, type=date.fromisoformat, help="data inserimento minima, AAAA-MM-GG")
    p.add_argument("--max", type=int, default=60, help="numero massimo di sondaggi da esaminare")
    p.add_argument("--pagine", type=int, default=10, help="pagine massime dell'elenco")
    args = p.parse_args()

    client = RegistroClient()
    db = SessionLocal()
    conteggio: Counter[str] = Counter()
    try:
        for n, (riga, pagina) in enumerate(client.elenca(dal=args.dal, pagine_max=args.pagine), start=1):
            if n > args.max:
                break
            intestazione = f"{riga.data_inserimento:%d/%m} | {riga.realizzatore[:22]:<22} | {(riga.titolo or '')[:42]:<42}"
            try:
                det = client.dettaglio(riga, pagina)
            except RegistroError as exc:
                conteggio["errore_rete"] += 1
                print(f"{intestazione} | ERRORE: {exc}")
                continue

            if not e_nazionale(det.meta.get("estensione")):
                conteggio["non_nazionale"] += 1
                print(f"{intestazione} | non nazionale ({det.meta.get('estensione')!r})")
                continue
            if det.pdf is None:
                conteggio["senza_pdf"] += 1
                print(f"{intestazione} | nessun PDF")
                continue

            try:
                esito = analizza_pdf(testo_da_pdf(det.pdf))
            except Exception as exc:  # noqa: BLE001 - un PDF illeggibile non deve fermare il replay
                conteggio["pdf_illeggibile"] += 1
                print(f"{intestazione} | PDF illeggibile: {exc!r}")
                continue

            conteggio[esito.stato] += 1
            if esito.stato == "non_intenzioni_di_voto":
                print(f"{intestazione} | non e' intenzione di voto")
                continue

            parsed = {r.nome_partito_raw: r.percentuale for r in esito.risultati}
            principali = " ".join(f"{s}={parsed.get(s, '-')}" for s in ("FDI", "PD", "M5S", "FI", "LEGA"))
            esito_db = ""
            if esito.stato == "ok":
                db_vals = valori_in_db(db, riga.realizzatore, riga.data_inserimento)
                if db_vals is None:
                    conteggio["assente_in_db"] += 1
                    esito_db = " | DB: assente (nuovo)"
                else:
                    diffs = confronta(parsed, db_vals)
                    if diffs:
                        conteggio["diverso_da_db"] += 1
                        esito_db = " | DB: DIVERSO -> " + "; ".join(diffs)
                    else:
                        conteggio["identico_a_db"] += 1
                        esito_db = " | DB: identico"
            print(f"{intestazione} | {esito.stato.upper()} {esito.motivo if esito.stato != 'ok' else ''} | {principali}{esito_db}")
    finally:
        db.close()

    print("\n=== RIEPILOGO ===")
    for chiave, valore in sorted(conteggio.items()):
        print(f"{chiave:>20}: {valore}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
