from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class CrawlerRun(Base):
    """Log di ogni esecuzione di job (crawler, aggregazione, affidabilità),
    usato dall'area admin per mostrare stato scheduler / log crawler (sez. 13)."""

    __tablename__ = "crawler_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    pollster_id: Mapped[int | None] = mapped_column(ForeignKey("pollsters.id"))
    tipo_job: Mapped[str] = mapped_column(String(50))
    iniziato_il: Mapped[datetime] = mapped_column(DateTime)
    terminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    stato: Mapped[str] = mapped_column(String(20), default="in_corso")
    nuovi_sondaggi: Mapped[int | None] = mapped_column(Integer)
    messaggio: Mapped[str | None] = mapped_column(Text)
