from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infra.db.base import Base


class ConflictReportModel(Base):
    __tablename__ = "conflict_reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("works.id"), nullable=False
    )
    episode_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("episodes.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    current_sentence: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_sentence: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    hallucination_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
