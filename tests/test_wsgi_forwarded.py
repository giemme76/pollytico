"""Test per pollhub/wsgi_forwarded.py: la correzione di wsgi.url_scheme
usata solo nel deploy cPanel/Passenger (passenger_wsgi.py), per far sì
che le URL assolute generate da FastAPI (canonical, og:url, og:image)
riflettano correttamente https quando il visitatore usa https, anche
se Apache/Passenger non propaga lo schema corretto nell'ambiente WSGI
di base."""

from __future__ import annotations

from pollhub.wsgi_forwarded import correggi_schema_forwarded


def _app_di_prova(environ, start_response):
    """Finta app WSGI: restituisce solo lo schema che ha ricevuto, per
    verificare cosa gli è arrivato dopo il wrapper."""
    start_response("200 OK", [("Content-Type", "text/plain")])
    return [environ["wsgi.url_scheme"].encode()]


def _chiama(environ: dict) -> str:
    corpo = []
    app_avvolta = correggi_schema_forwarded(_app_di_prova)
    risultato = app_avvolta(environ, lambda *a, **kw: None)
    for chunk in risultato:
        corpo.append(chunk.decode())
    return "".join(corpo)


class TestCorreggiSchemaForwarded:
    def test_x_forwarded_proto_https_sovrascrive_http(self):
        environ = {"wsgi.url_scheme": "http", "HTTP_X_FORWARDED_PROTO": "https"}
        assert _chiama(environ) == "https"

    def test_x_forwarded_proto_con_catena_di_proxy_usa_il_primo(self):
        # Più proxy in cascata: il primo valore è quello del client originale.
        environ = {"wsgi.url_scheme": "http", "HTTP_X_FORWARDED_PROTO": "https, http"}
        assert _chiama(environ) == "https"

    def test_variabile_https_on_usata_come_fallback(self):
        # Nessun header X-Forwarded-Proto, ma HTTPS=on nell'ambiente
        # (comportamento tipico di Apache quando termina SSL lui stesso).
        environ = {"wsgi.url_scheme": "http", "HTTPS": "on"}
        assert _chiama(environ) == "https"

    def test_nessun_segnale_lascia_lo_schema_invariato(self):
        environ = {"wsgi.url_scheme": "http"}
        assert _chiama(environ) == "http"

    def test_richiesta_http_genuina_non_viene_forzata_a_https(self):
        # Un vero X-Forwarded-Proto: http (es. redirect http->https
        # gestito altrove) non deve essere alterato in https.
        environ = {"wsgi.url_scheme": "https", "HTTP_X_FORWARDED_PROTO": "http"}
        assert _chiama(environ) == "http"
