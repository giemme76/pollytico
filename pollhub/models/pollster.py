from __future__ import annotations

from sqlalchemy import Boolean, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Pollster(Base):
    __tablename__ = "pollsters"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    sito: Mapped[str | None] = mapped_column(String(255))
    affidabilita: Mapped[float | None] = mapped_column(Numeric(5, 2))
    bias: Mapped[float | None] = mapped_column(Numeric(5, 2))
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)

    polls: Mapped[list["Poll"]] = relationship(back_populates="pollster")
