# PollHub Italia (working title)

Piattaforma dati per la raccolta, normalizzazione e aggregazione dei sondaggi politici
italiani: crawler automatici, medie pesate, trend storici, simulatore elettorale.

Live: [giemme76.com/pollytico](https://giemme76.com/pollytico/)

## Struttura

```
pollhub/
├── crawler/      # un modulo per istituto (swg.py, ipsos.py, ...), conformi a crawler/base.py
├── services/     # normalizzazione, aggregazione, statistiche, simulatore, affidabilità, commenti AI
├── api/          # router FastAPI (REST, sez. 8 del documento requisiti) + autenticazione
├── web/          # pagine HTML (Jinja2, design editoriale proprietario, SVG a mano), sostituibile da React in futuro
├── scheduler/    # job schedulati (orario/notturno/settimanale)
├── models/       # modelli SQLAlchemy (rispecchiano schema.sql)
└── db/           # sessione DB

scripts/run_job.py   # CLI per lanciare un job da cron (usato in produzione su hosting condiviso)
schema.sql            # schema MySQL 8 completo (tabelle, indici, FK, seed partiti/coalizioni/alias)
passenger_wsgi.py      # adapter ASGI->WSGI per il deploy su cPanel/Passenger
```

## Cosa fa oggi, davvero (non solo scaffolding)

- **Crawler**: SWG, Tecnè, Ipsos, EMG, Euromedia, Quorum, Demopolis, Noto, YouTrend
  leggono le tabelle di sondaggi italiani mantenute su Wikipedia (fonte più stabile e
  strutturata rispetto a comunicati stampa/PDF sparsi dei singoli istituti), tramite un
  parser condiviso (`crawler/wikipedia_source.py`).
- **Normalizzazione**: ogni nome partito grezzo viene mappato a una sigla univoca tramite
  `party_aliases`; un alias sconosciuto blocca SOLO quel risultato (non l'intero sondaggio)
  e viene segnalato nel log della run, mai indovinato automaticamente.
- **Job orario** (`job_controlla_nuovi_sondaggi`): esegue i crawler attivi, normalizza,
  deduplica su (istituto, data rilevazione, committente), persiste solo i sondaggi nuovi.
- **Registro nazionale** (`scripts/importa_registro.py --scrivi`, cron giornaliero): legge
  gli ultimi 14 giorni dal sito ufficiale e inserisce solo i sondaggi che superano tutti i
  controlli del parser a regole. L'import dal mirror non fa più parte del job orario.
- **Job notturno** (`job_ricalcola_aggregati`): media, media pesata (decadimento
  esponenziale sulla recency, non a gradini) e trend 7/30/90 giorni per ogni partito.
- **Job settimanale** (`job_ricalcola_affidabilita`): confronta l'ultimo sondaggio di ogni
  istituto prima di ogni elezione con il risultato reale, ne deriva affidabilità e bias
  (direzionale: verso quale coalizione l'istituto tende a sbagliare).
- **Simulatore elettorale**: allocazione seggi reale per il Rosatellum bis (quota
  proporzionale con quoziente naturale e maggiori resti + soglie di sbarramento, quota
  maggioritaria approssimata con cube law), dietro un'interfaccia `ElectoralLaw`
  sostituibile quando la riforma in discussione in Parlamento diventerà legge.
- **Autenticazione admin**: login JWT, ruoli `admin`/`editor`, endpoint di gestione
  sondaggi protetti per ruolo.
- **Dashboard Home**: layout editoriale mobile-first (serif + sans, sfondo `#f6f4ef`,
  card 480px), media nazionale per coalizione con delta vs 30gg, grafico di andamento
  a SVG disegnato a mano (coordinate calcolate lato Python, non Chart.js), composizione
  coalizioni, affidabilità istituti, ultimi sondaggi — toggle 30/90/180gg via query
  string (`?range=`), gestisce esplicitamente lo stato "nessun dato ancora" invece di
  andare in errore.

## Avvio locale (Docker)

```bash
cp .env.example .env
docker compose up --build
```

L'API sarà disponibile su `http://localhost:8000`, la documentazione OpenAPI su `/docs`,
la dashboard su `/`.

## Deploy su hosting condiviso (cPanel, senza root/Docker)

Vedi [`DEPLOY_CPANEL.md`](./DEPLOY_CPANEL.md) per la procedura completa: database via
phpMyAdmin, Setup Python App/Passenger con `passenger_wsgi.py`, Cron Job al posto di uno
scheduler in-process (che su hosting condiviso rischia di non girare mai con regolarità).

## API principali

```
GET  /                      dashboard home
GET  /health                healthcheck

GET  /api/polls             elenco sondaggi
GET  /api/poll/{id}         dettaglio sondaggio
GET  /api/aggregate         ultimo aggregato per partito
GET  /api/trend/{sigla}     serie storica di un partito
GET  /api/pollsters         istituti
GET  /api/parties           partiti

POST /api/auth/login        login (email/password -> JWT)

GET    /api/admin/crawler-log        log esecuzioni job (admin, editor)
DELETE /api/admin/polls/{id}         elimina sondaggio (solo admin)
PATCH  /api/admin/polls/{id}/stato   marca duplicato/escluso (admin, editor)
```

## Decisioni architetturali chiave

- **Alias partiti**: ogni sondaggio grezzo viene normalizzato tramite `party_aliases`,
  mai per matching euristico a runtime — un alias sconosciuto blocca l'import di quel
  singolo risultato e va risolto dall'area admin, per evitare dati sporchi silenziosi.
- **raw_payload**: ogni `poll` conserva il payload grezzo del crawler in una colonna JSON,
  per poter ricostruire in caso di bug nella normalizzazione senza ri-scrappare la fonte.
- **Peso del sondaggio**: decadimento esponenziale continuo sulla recency (non a gradini),
  vedi `services/aggregation.py`.
- **Bias dell'istituto**: non l'errore medio semplice (che tende a cancellarsi), ma la
  differenza tra l'errore medio sui partiti di centrodestra e quello sui partiti di
  centrosinistra — vedi `services/reliability.py`.
- **Legge elettorale**: isolata dietro l'interfaccia `ElectoralLaw` in `services/simulator.py`,
  sostituibile quando la riforma in corso diventerà legge, senza toccare il resto del
  simulatore. Le semplificazioni rispetto alla legge reale sono dichiarate esplicitamente
  nel docstring della classe.
- **Commenti AI**: generati da template Python con variabili già calcolate, non da sintesi
  libera di un LLM sui numeri grezzi (vedi `services/ai_summary.py`) — evita che un LLM
  presenti come trend reale un errore di arrotondamento.
- **Scheduler in produzione**: su hosting condiviso APScheduler in-process è sostituito da
  Cron Job + `scripts/run_job.py`, perché Passenger può terminare processi idle in
  qualsiasi momento.

## Roadmap / prossimi passi

- Popolare il resto delle pagine web (partito, istituto, sondaggio) sul modello della home
- Alert personalizzati (sez. 12 del documento requisiti)
- API pubbliche + rate limiting
- Calibrare l'esponente della cube law del simulatore su dati elettorali reali

## Fonti dei dati e licenze

- Registro nazionale dei sondaggi politici elettorali (L. 28/2000).
- Dataset dei sondaggi a cura di
  [Ruggero Marino Lazzaroni](https://github.com/ruggsea/llm_italian_poll_scraper),
  licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); i dati sono
  normalizzati e aggregati da Pollytico.
- [Supermedia YouTrend/AGI](https://www.youtrend.it/la-supermedia/).
- Wikipedia, i cui testi sono distribuiti con licenza
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
