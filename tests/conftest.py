"""Fixture condivise per tutta la suite di test.

Pattern usato in tutta questa sessione per verificare le modifiche a
mano (SQLite in-memory + StaticPool, override di get_db, TestClient su
route reali): qui viene fissato una volta per tutte come fixture pytest
invece di essere riscritto ogni volta in uno script usa-e-getta.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from pollhub.models.base import Base
from pollhub.models.party import Coalition, Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster


@pytest.fixture()
def db_session():
    """Sessione SQLAlchemy su un DB SQLite in-memory, isolata per test.

    StaticPool + connessione condivisa: senza di questo, ogni nuova
    connessione SQLite in-memory vedrebbe un DB vuoto diverso, e le
    tabelle create in `Base.metadata.create_all` sparirebbero appena
    la connessione che le ha create viene rilasciata al pool.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session):
    """TestClient FastAPI con get_db sovrascritto sulla sessione di test,
    cosi' le route web/API leggono/scrivono sullo stesso SQLite in-memory
    del test invece che sul MySQL di produzione."""
    from fastapi.testclient import TestClient

    from pollhub.api.main import app
    from pollhub.db.session import get_db

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture()
def fixture_base(db_session):
    """Un piccolo scenario di base riusabile: un istituto, una coalizione
    con un partito dentro. I test che hanno bisogno di più sondaggi
    aggiungono Poll/PollResult sopra a questo, senza dover ricostruire
    da zero pollster/coalizione/partito ogni volta."""
    pollster = Pollster(nome="TestIstituto", slug="test-istituto", affidabilita=90.0)
    coalizione = Coalition(nome="Centrodestra", sigla="CDX", colore="#123456", attivo=True)
    partito = Party(
        nome="Fratelli d'Italia",
        sigla="FDI",
        colore="#123456",
        attivo=True,
        coalizione=coalizione,
    )
    db_session.add_all([pollster, coalizione, partito])
    db_session.commit()
    return {"pollster": pollster, "coalizione": coalizione, "partito": partito}


def crea_sondaggio(
    db_session,
    pollster: Pollster,
    partito: Party,
    data_rilevazione: date,
    percentuale: float,
    campione: int | None = 1000,
) -> Poll:
    """Helper usato da più test per creare in un colpo solo Poll +
    PollResult (i due sempre vanno di pari passo nello schema)."""
    poll = Poll(
        pollster=pollster,
        data_rilevazione=data_rilevazione,
        data_pubblicazione=data_rilevazione,
        stato="attivo",
        campione=campione,
    )
    db_session.add(poll)
    db_session.flush()
    db_session.add(PollResult(poll_id=poll.id, party_id=partito.id, percentuale=percentuale))
    db_session.commit()
    return poll
