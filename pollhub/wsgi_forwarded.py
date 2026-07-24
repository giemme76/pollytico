"""Middleware WSGI che corregge `wsgi.url_scheme` in base all'header
`X-Forwarded-Proto` (o alla variabile `HTTPS`), da usare SOLO nel path
di deploy cPanel/Passenger (vedi passenger_wsgi.py).

Perché serve: Apache termina la connessione SSL prima di passare la
richiesta a Passenger/mod_wsgi. A seconda della configurazione, questo
può risultare in `environ["wsgi.url_scheme"] == "http"` anche per
richieste arrivate in https, perché Apache/Passenger non propaga
sempre correttamente lo schema originale nell'ambiente WSGI. Effetto
osservato in produzione: il redirect canonical/`og:url`/`og:image`
generati da `request.url_for(...)` (che leggono `scope["scheme"]`,
derivato da `wsgi.url_scheme`) mostravano `http://` invece di
`https://` per pollytico.it, nonostante il sito fosse servito
correttamente in https.

Questo wrapper va messo attorno all'app WSGI risultante da
`a2wsgi.ASGIMiddleware`, PRIMA che l'ambiente arrivi al livello ASGI:
così FastAPI/Starlette costruiscono URL assolute con lo schema giusto.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any


def correggi_schema_forwarded(app: Callable[..., Iterable[bytes]]) -> Callable[..., Iterable[bytes]]:
    def wrapped(environ: dict[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        forwarded_proto = environ.get("HTTP_X_FORWARDED_PROTO")
        if forwarded_proto:
            # Se il proxy passa più valori separati da virgola (catena di
            # proxy), il primo è quello del client originale.
            environ["wsgi.url_scheme"] = forwarded_proto.split(",")[0].strip().lower()
        elif environ.get("HTTPS", "").lower() in ("on", "1", "true"):
            environ["wsgi.url_scheme"] = "https"
        return app(environ, start_response)

    return wrapped
