# PollHub Italia (working title)

Piattaforma dati per la raccolta, normalizzazione e aggregazione dei sondaggi politici italiani.

## Struttura

```
pollhub/
├── crawler/      # un modulo per istituto (swg.py, ipsos.py, ...), conformi a crawler/base.py
├── services/     # normalizzazione, aggregazione, statistiche, simulatore, affidabilità, commenti AI
├── api/          # router FastAPI (REST, sez. 8 del documento requisiti)
├── web/          # templates Jinja2 + static + charts (fase MVP), sostituibile da React in futuro
├── scheduler/    # job APScheduler (orario/notturno/settimanale)
├── models/       # modelli SQLAlchemy (rispecchiano schema.sql)
└── db/           # sessione DB
```

`schema.sql` nella root contiene lo schema MySQL 8 completo (tabelle, indici, foreign key,
seed iniziale di coalizioni/partiti/alias).

## Avvio locale

```bash
cp .env.example .env
docker compose up --build
```

L'API sarà disponibile su `http://localhost:8000`, la documentazione OpenAPI su `/docs`.

## Stato del progetto

Scaffolding iniziale: struttura cartelle, modelli DB, interfaccia crawler comune,
scheletri dei servizi core (aggregazione, simulatore, normalizzazione). I singoli
crawler, l'autenticazione admin e il popolamento del frontend sono da implementare
(vedi i `TODO` nei rispettivi file, in linea con la roadmap MVP del documento requisiti).

## Decisioni architetturali chiave

- **Alias partiti**: ogni sondaggio grezzo viene normalizzato tramite `party_aliases`,
  mai per matching euristico a runtime — un alias sconosciuto blocca l'import e va
  risolto dall'area admin, per evitare dati sporchi silenziosi.
- **raw_payload**: ogni `poll` conserva il payload grezzo del crawler in una colonna JSON,
  per poter ricostruire in caso di bug nella normalizzazione senza ri-scrappare la fonte.
- **Peso del sondaggio**: decadimento esponenziale continuo sulla recency (non a gradini),
  vedi `services/aggregation.py`.
- **Legge elettorale**: isolata dietro l'interfaccia `ElectoralLaw` in `services/simulator.py`,
  sostituibile quando la normativa sarà definitiva.
- **Commenti AI**: generati da template Python con variabili già calcolate, non da sintesi
  libera di un LLM sui numeri grezzi (vedi `services/ai_summary.py`).
