from __future__ import annotations

from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Aggregate(Base):
    __tablename__ = "aggregate"

    id: Mapped[int] = mapped_column(primary_key=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"))
    data: Mapped[date] = mapped_column(Date)
    media: Mapped[float | None] = mapped_column(Numeric(5, 2))
    media_pesata: Mapped[float | None] = mapped_column(Numeric(5, 2))
    trend7: Mapped[float | None] = mapped_column(Numeric(5, 2))
    trend30: Mapped[float | None] = mapped_column(Numeric(5, 2))
    trend90: Mapped[float | None] = mapped_column(Numeric(5, 2))
    variazione: Mapped[float | None] = mapped_column(Numeric(5, 2))
    n_sondaggi: Mapped[int | None] = mapped_column(Integer)
