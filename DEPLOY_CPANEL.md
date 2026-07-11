# Deploy su hosting cPanel condiviso (senza root/Docker)

Questa guida presuppone un piano cPanel classico (shared o reseller):
niente accesso root, niente Docker. Il `docker-compose.yml`/`Dockerfile`
nella root del progetto NON si usano qui: sono per un eventuale VPS con
accesso root in futuro.

## 0. Cosa cambia rispetto al Docker

| Componente | In locale/Docker | Su cPanel condiviso |
|---|---|---|
| Server app | Uvicorn/Gunicorn | Passenger (via `passenger_wsgi.py` + adapter `a2wsgi`) |
| Scheduler | APScheduler in-process | Cron Jobs di cPanel + `scripts/run_job.py` |
| Database | container MySQL 8 | MySQL creato da cPanel (di solito 8.x, verificare) |
| Crawler | requests + BeautifulSoup | Uguale — nessun Playwright/Chromium richiesto |

Il motivo del cambio scheduler: su hosting condiviso Passenger può
terminare o riciclare un processo idle in qualsiasi momento, quindi uno
scheduler che gira dentro il processo dell'app (APScheduler) rischia di
non eseguirsi mai con regolarità. I Cron Job di cPanel sono il
meccanismo pensato apposta per questo scenario.

## 1. Database MySQL

1. cPanel → **MySQL Databases**: crea un database (es. `pollhub`) e un
   utente, assegnagli tutti i privilegi sul database. cPanel
   antepone automaticamente il tuo username agli identificatori, quindi
   il nome reale sarà tipo `utente_pollhub` / `utente_pollhubuser`.
2. Importa lo schema: cPanel → **phpMyAdmin** → seleziona il database →
   scheda *Importa* → carica `schema.sql`. In alternativa, se hai
   accesso al terminale con il client `mysql` disponibile:
   ```bash
   mysql -u utente_pollhubuser -p utente_pollhub < schema.sql
   ```
3. Annota la stringa di connessione finale, ti serve al punto 3:
   ```
   mysql+pymysql://utente_pollhubuser:PASSWORD@localhost:3306/utente_pollhub
   ```

## 2. Setup Python App (Passenger)

1. cPanel → **Setup Python App** → *Create Application*.
2. Versione Python: la più recente disponibile compatibile con
   `requirements.txt` (il progetto è scritto per 3.13, ma va bene anche
   3.11/3.12 se è l'unica disponibile: non usa sintassi specifica di 3.13).
3. *Application root*: la cartella dove hai caricato il progetto (es.
   `pollytico`, caricata via Git/FTP/File Manager).
4. *Application URL*: il (sotto)dominio che vuoi usare.
5. *Application startup file*: `passenger_wsgi.py` (già presente nella
   root del repo).
6. *Application Entry point*: `application` (la variabile esposta da
   `passenger_wsgi.py`).
7. Crea l'app. cPanel mostrerà un comando tipo:
   ```bash
   source /home/UTENTE/virtualenv/pollytico/3.12/bin/activate && cd /home/UTENTE/pollytico
   ```
   Copialo: ti serve per installare le dipendenze e per i Cron Job.

## 3. Installazione dipendenze

Apri il **Terminal** di cPanel (o SSH se disponibile) e lancia il
comando copiato al punto precedente, poi:

```bash
pip install -r requirements.txt
```

Se l'installazione di `bcrypt` (usato da `passlib`) fallisce per
mancanza di un compilatore, prova `pip install bcrypt --only-binary :all:`
prima di reinstallare `requirements.txt` — sulla maggior parte degli
hosting condivisi la wheel precompilata risolve senza bisogno di gcc.

## 4. Variabili d'ambiente

Crea un file `.env` nella root dell'app (stessa cartella di
`passenger_wsgi.py`), copiando `.env.example` e compilando almeno:

```
DATABASE_URL=mysql+pymysql://utente_pollhubuser:PASSWORD@localhost:3306/utente_pollhub
SECRET_KEY=<genera una stringa lunga e casuale, es. con `openssl rand -hex 32`>
ACCESS_TOKEN_EXPIRE_MINUTES=60
```

`passenger_wsgi.py` non carica `.env` automaticamente: se il tuo
provider supporta le "Environment Variables" nella UI di Setup Python
App, è più affidabile impostarle lì. In alternativa aggiungi in cima a
`passenger_wsgi.py`:

```python
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent / ".env")
```

(subito dopo il blocco `sys.path.insert`, prima di importare `pollhub`).

## 5. Riavvio e verifica

1. Torna su **Setup Python App** → *Restart*.
2. Visita `https://tuodominio/health`: deve rispondere `{"status": "ok"}`.
3. Se vedi un errore 500, controlla i log dell'app (link *Errors* nella
   stessa pagina di Setup Python App) prima di cambiare qualunque cosa:
   quasi sempre è una variabile d'ambiente mancante o una dipendenza non
   installata nel virtualenv giusto.

### Se il tuo Passenger non gradisce l'adapter WSGI

Se, nonostante tutto, l'app non parte con `passenger_wsgi.py`, il
fallback usato da diverse guide comunitarie per FastAPI su cPanel è
lanciare Uvicorn a mano su una porta interna e fare da reverse proxy con
`.htaccess`:

```bash
# nel Terminal di cPanel, dentro il virtualenv
uvicorn pollhub.api.main:app --host 0.0.0.0 --port 8001
```

e in `.htaccess` nella root dell'app:

```
RewriteEngine On
RewriteCond %{HTTPS} !=on
RewriteRule ^(.*)$ https://%{HTTP_HOST}/$1 [R=301,L]
RewriteRule ^(.*)$ http://127.0.0.1:8001/$1 [P,L]
```

Attenzione: questo processo Uvicorn NON è supervisionato da Passenger,
quindi se il terminale si chiude o il processo crasha l'app resta giù
finché non lo rilanci a mano. È un fallback accettabile per un primo
test, non per l'uso quotidiano: preferisci sempre `passenger_wsgi.py`
se il tuo hosting lo supporta.

## 6. Cron Job per crawler/aggregazione/affidabilità

cPanel → **Cron Jobs**. Usa il path del Python del virtualenv (quello
mostrato al punto 2, dentro `bin/python`), non un `python3` di sistema
che non avrebbe le dipendenze installate.

```
0 * * * *   /home/UTENTE/virtualenv/pollytico/3.12/bin/python /home/UTENTE/pollytico/scripts/run_job.py crawler       >> /home/UTENTE/logs/pollhub_crawler.log 2>&1
0 3 * * *   /home/UTENTE/virtualenv/pollytico/3.12/bin/python /home/UTENTE/pollytico/scripts/run_job.py aggregation   >> /home/UTENTE/logs/pollhub_aggregation.log 2>&1
0 4 * * 0   /home/UTENTE/virtualenv/pollytico/3.12/bin/python /home/UTENTE/pollytico/scripts/run_job.py reliability   >> /home/UTENTE/logs/pollhub_reliability.log 2>&1
```

Crea prima la cartella dei log (`mkdir -p /home/UTENTE/logs`), altrimenti
il cron fallisce silenziosamente al primo giro per mancanza della
destinazione di output.

Verifica che i job girino davvero controllando `crawler_runs` dall'area
admin (`GET /api/admin/crawler-log`, richiede login) invece di fidarti
solo del fatto che il cron non abbia dato errore.

## 7. Checklist finale

- [ ] `schema.sql` importato nel database cPanel
- [ ] `.env` compilato con `DATABASE_URL` e `SECRET_KEY` reali (mai i
      valori di esempio)
- [ ] `passenger_wsgi.py` avviato senza errori, `/health` risponde
- [ ] i tre Cron Job creati e con almeno una riga di log ciascuno dopo
      la prima esecuzione
- [ ] almeno un utente admin inserito manualmente nella tabella `users`
      (hash della password con `passlib`, non testo in chiaro — vedi
      `pollhub/services/auth.hash_password`)
