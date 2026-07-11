from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Coalition(Base):
    __tablename__ = "coalitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100))
    sigla: Mapped[str | None] = mapped_column(String(30), unique=True)
    colore: Mapped[str | None] = mapped_column(String(7))
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)

    parties: Mapped[list["Party"]] = relationship(back_populates="coalizione")


class Party(Base):
    __tablename__ = "parties"

    id: Mapped[int] = mapped_column(primary_key=True)
    sigla: Mapped[str] = mapped_column(String(20), unique=True)  # es. FDI, PD, M5S
    nome: Mapped[str] = mapped_column(String(150))
    colore: Mapped[str | None] = mapped_column(String(7))
    coalizione_id: Mapped[int | None] = mapped_column(ForeignKey("coalitions.id"))
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)

    coalizione: Mapped["Coalition | None"] = relationship(back_populates="parties")
    aliases: Mapped[list["PartyAlias"]] = relationship(back_populates="party")


class PartyAlias(Base):
    __tablename__ = "party_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"))
    alias: Mapped[str] = mapped_column(String(150))
    fonte: Mapped[str | None] = mapped_column(String(100))

    party: Mapped["Party"] = relationship(back_populates="aliases")
