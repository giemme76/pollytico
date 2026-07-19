from __future__ import annotations

from datetime import date

from sqlalchemy import JSON, Date, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Poll(Base):
    __tablename__ = "polls"

    id: Mapped[int] = mapped_column(primary_key=True)
    pollster_id: Mapped[int] = mapped_column(ForeignKey("pollsters.id"))
    data_rilevazione: Mapped[date] = mapped_column(Date)
    data_pubblicazione: Mapped[date] = mapped_column(Date)
    committente: Mapped[str | None] = mapped_column(String(150))
    campione: Mapped[int | None] = mapped_column(Integer)
    metodo: Mapped[str | None] = mapped_column(String(100))
    fonte: Mapped[str | None] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(String(500))
    note: Mapped[str | None] = mapped_column(Text)
    # Percentuale di indecisi e affluenza dichiarata dall'istituto: non
    # sono colonne strutturate in tutte le fonti (per ora popolate solo
    # dal registro nazionale per Demopolis, l'unico istituto verificato
    # con un formato consistente — vedi crawler/registro_nazionale_sondaggi.py),
    # quindi restano NULL per gli altri sondaggi.
    indecisi: Mapped[float | None] = mapped_column(Numeric(5, 2))
    affluenza: Mapped[float | None] = mapped_column(Numeric(5, 2))
    raw_payload: Mapped[dict | None] = mapped_column(JSON)
    stato: Mapped[str] = mapped_column(String(20), default="attivo")
    inserito_da: Mapped[str] = mapped_column(String(20), default="crawler")

    pollster: Mapped["Pollster"] = relationship(back_populates="polls")
    risultati: Mapped[list["PollResult"]] = relationship(back_populates="poll")


class PollResult(Base):
    __tablename__ = "poll_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    poll_id: Mapped[int] = mapped_column(ForeignKey("polls.id"))
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"))
    percentuale: Mapped[float] = mapped_column(Numeric(5, 2))

    poll: Mapped["Poll"] = relationship(back_populates="risultati")
