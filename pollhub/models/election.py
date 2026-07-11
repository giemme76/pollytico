from __future__ import annotations

from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Election(Base):
    __tablename__ = "elections"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    data: Mapped[date] = mapped_column(Date)
    tipo: Mapped[str] = mapped_column(String(20))
    legge_elettorale: Mapped[str | None] = mapped_column(String(100))

    risultati: Mapped[list["ElectionResult"]] = relationship(back_populates="election")


class ElectionResult(Base):
    __tablename__ = "election_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    election_id: Mapped[int] = mapped_column(ForeignKey("elections.id"))
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"))
    percentuale: Mapped[float] = mapped_column(Numeric(5, 2))
    seggi_camera: Mapped[int | None] = mapped_column(Integer)
    seggi_senato: Mapped[int | None] = mapped_column(Integer)

    election: Mapped["Election"] = relationship(back_populates="risultati")
