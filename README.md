# Pollytico

Piattaforma indipendente di raccolta, normalizzazione e aggregazione dei sondaggi politici
italiani: raccolta automatica, medie pesate, trend storici, affidabilità degli istituti e
simulatore dei seggi.

Sito: [pollytico.it](https://pollytico.it/)

## Cosa fa

- **Pagine web**: home, sondaggi, partiti, istituti e simulatore (FastAPI + Jinja2,
  grafici SVG generati lato server).
- **Medie e trend**: media e media pesata (decadimento esponenziale sulla recency) e trend
  a 7, 30 e 90 giorni per partito.
- **Affidabilità degli istituti**: confronto tra l'ultimo sondaggio prima di un'elezione e
  il risultato reale, con il bias verso una coalizione.
- **Simulatore elettorale**: riparto dei seggi con la nuova legge ("Stabilicum", usata di
  default) e con il Rosatellum bis. Le semplificazioni sono dichiarate in
  [`pollhub/services/simulator.py`](./pollhub/services/simulator.py).
- **API REST** e area amministrativa con login JWT.

## Come arrivano i dati

### Registro ufficiale dei sondaggi

[`scripts/importa_registro.py`](./scripts/importa_registro.py) legge direttamente
[sondaggipoliticoelettorali.it](https://www.sondaggipoliticoelettorali.it), una volta al
giorno, gli ultimi 14 giorni. Nessun LLM: il PDF di ogni sondaggio è letto da un parser a
regole.

Un sondaggio entra solo se:

- l'estensione territoriale dichiarata è nazionale;
- sono presenti FdI, PD, M5S, Forza Italia e Lega, ciascun partito una sola volta;
- la somma delle liste è tra 95 e 105;
- nessuna riga con un partito noto resta illeggibile.

Gli altri risultano "da controllare" e per ora **non vengono importati**: il registro
contiene quindi più sondaggi di quelli mostrati. La data usata è quella di inserimento nel
registro. I duplicati e le ripubblicazioni con gli stessi valori vengono saltati.

```bash
python scripts/importa_registro.py            # prova: non scrive nulla
python scripts/importa_registro.py --scrivi   # inserisce e ricalcola le medie
python scripts/importa_registro.py --dal 2026-11-11
```

Le richieste al sito sono distanziate: è un servizio pubblico, non va sovraccaricato.

### Altre fonti

- Tabelle di Wikipedia per i singoli istituti e Supermedia YouTrend/AGI, lette dal job
  `crawler`.
- Lo storico fino al 10/11/2026 viene dal dataset indicato in
  [Fonti dei dati e licenze](#fonti-dei-dati-e-licenze). Il suo import automatico è spento.
- Inserimento manuale: `scripts/aggiungi_sondaggio.py`.

## Struttura

```
pollhub/
├── crawler/     # fonti: registro ufficiale (client + parser), Wikipedia, Supermedia
├── services/    # importazione, aggregazione, simulatore, affidabilità, commenti
├── api/         # router REST, autenticazione, webhook di deploy
├── web/         # pagine HTML
├── scheduler/   # job (nuovi sondaggi, aggregati, affidabilità)
├── models/      # modelli SQLAlchemy
└── db/          # sessione DB

scripts/             # comandi da terminale e da cron
tests/               # test pytest
schema.sql           # schema MySQL 8 con partiti, coalizioni e alias
passenger_wsgi.py    # adapter per cPanel/Passenger
```

## Avvio locale

### Con Docker

```bash
cp .env.example .env              # imposta SECRET_KEY
docker compose up --build
```

Sito su `http://localhost:8000`, documentazione delle API su `/docs`. Il database parte
con `schema.sql` (partiti, coalizioni, alias) ma senza sondaggi. Per importarli:

```bash
docker compose exec app python scripts/importa_registro.py --scrivi
```

`DATABASE_URL` è impostata da `docker-compose.yml` e prevale su quella in `.env`.
`schema.sql` viene caricato solo alla prima creazione del database: per ripartire da zero,
`docker compose down -v` (cancella i dati locali).

### Senza Docker

Servono Python 3.10 o 3.11 e MySQL 8.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                                   # i test usano SQLite in memoria

cp .env.example .env                     # imposta DATABASE_URL e SECRET_KEY
mysql -u UTENTE -p NOME_DB < schema.sql
uvicorn pollhub.api.main:app --reload --env-file .env
```

`SECRET_KEY` va sempre impostata con un valore lungo e casuale: il valore di ripiego nel
codice è pubblico. Per generarne uno:
`python -c "import secrets; print(secrets.token_hex(32))"`.

## Produzione (hosting condiviso cPanel)

La procedura è in [`DEPLOY_CPANEL.md`](./DEPLOY_CPANEL.md). Al posto di uno scheduler
sempre attivo si usano i Cron Job:

| Quando | Comando |
|---|---|
| ogni ora | `scripts/run_job.py crawler` |
| ogni giorno | `scripts/importa_registro.py --scrivi` |
| ogni notte | `scripts/run_job.py aggregation` |
| ogni settimana | `scripts/run_job.py reliability` |

Il deploy automatico usa un webhook GitHub firmato (`DEPLOY_WEBHOOK_SECRET`) che esegue
`scripts/deploy.sh`.

## API principali

```
GET  /health                 healthcheck
GET  /api/polls              elenco sondaggi
GET  /api/poll/{id}          dettaglio sondaggio
GET  /api/aggregate          ultimo aggregato per partito
GET  /api/trend/{sigla}      serie storica di un partito
GET  /api/pollsters          istituti
GET  /api/parties            partiti
POST /api/auth/login         login (email/password -> JWT)

GET    /api/admin/crawler-log         log dei job (admin, editor)
DELETE /api/admin/polls/{id}          elimina un sondaggio (admin)
PATCH  /api/admin/polls/{id}/stato    duplicato/escluso (admin, editor)
```

## Scelte di progetto

- **Meglio un buco che un numero sbagliato**: nel registro, ciò che non supera i controlli
  resta fuori.
- **Alias dei partiti**: le fonti diverse dal registro passano da `party_aliases`; il parser
  del registro riconosce i partiti con un elenco di pattern.
- **Commenti automatici** generati da template su numeri già calcolati, non da un LLM.

## Limiti noti e prossimi passi

- Recuperare i sondaggi "da controllare" gestendo i formati non ancora letti.
- Avvisi se l'importazione fallisce o non arrivano sondaggi da 7 giorni.

## Licenza

Copyright (C) 2026 Giemme76

Il codice è distribuito con licenza
[GNU Affero General Public License, solo versione 3](./LICENSE) (`AGPL-3.0-only`), senza
alcuna garanzia. Chi modifica il programma e lo offre come servizio in rete deve mettere a
disposizione degli utenti anche il codice modificato.

La licenza riguarda il codice, **non i dati**: per quelli valgono le condizioni delle
rispettive fonti.

## Fonti dei dati e licenze

- Registro nazionale dei sondaggi politici elettorali (L. 28/2000).
- Dataset dei sondaggi a cura di
  [Ruggero Marino Lazzaroni](https://github.com/ruggsea/llm_italian_poll_scraper),
  licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); i dati sono
  normalizzati e aggregati da Pollytico.
- [Supermedia YouTrend/AGI](https://www.youtrend.it/la-supermedia/).
- Wikipedia, i cui testi sono distribuiti con licenza
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

---

Realizzato da [Giemme76](https://giemme76.com/)
([LinkedIn](https://www.linkedin.com/company/giemme76/)).
