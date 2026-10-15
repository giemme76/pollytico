"""Entry point per Phusion Passenger su cPanel ("Setup Python App").

Passenger su hosting condiviso si aspetta un'app WSGI (`application`),
mentre FastAPI è ASGI. Invece di affidarci al supporto ASGI nativo di
Passenger (disponibile solo da certe versioni in su e non garantito su
tutti i provider), usiamo `a2wsgi` per adattare l'app FastAPI a WSGI:
funziona su qualunque versione di Passenger che cPanel espone.

Questo file NON serve in locale/Docker (lì si usa Uvicorn/Gunicorn
direttamente, vedi Dockerfile) — serve solo per il deploy su hosting
condiviso. Vedi DEPLOY_CPANEL.md per la procedura completa.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Su alcuni hosting Passenger non aggiunge automaticamente la root
# dell'app al PYTHONPATH: lo forziamo qui per essere sicuri che
# `import pollhub` funzioni indipendentemente dalla configurazione.
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Su hosting condiviso le variabili (DB, chiavi) stanno nel .env della root
# dell'app: Passenger non lo legge da solo.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent / ".env")

from a2wsgi import ASGIMiddleware  # noqa: E402

from pollhub.api.main import app as _app_fastapi  # noqa: E402
from pollhub.wsgi_forwarded import correggi_schema_forwarded  # noqa: E402

# correggi_schema_forwarded corregge wsgi.url_scheme da X-Forwarded-Proto/HTTPS
# PRIMA che l'ambiente arrivi ad a2wsgi: senza, le URL assolute generate da
# FastAPI (canonical, og:url, og:image) su pollytico.it risultavano in
# http:// invece di https:// pur essendo il sito servito in https — vedi
# pollhub/wsgi_forwarded.py per i dettagli.
application = correggi_schema_forwarded(ASGIMiddleware(_app_fastapi))
