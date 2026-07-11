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

from a2wsgi import ASGIMiddleware  # noqa: E402

from pollhub.api.main import app as _app_fastapi  # noqa: E402

application = ASGIMiddleware(_app_fastapi)
