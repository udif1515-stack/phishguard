"""Portable relational schema for shared scan metadata."""

from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Scan(Base):
    __tablename__ = "scans"
    __table_args__ = (
        CheckConstraint("input_type IN ('TXT', 'EML', 'Text')", name="valid_input_type"),
        CheckConstraint("risk_score BETWEEN 0 AND 100", name="valid_risk_score"),
        CheckConstraint("risk_level IN ('Low', 'Medium', 'High', 'Critical')", name="valid_risk_level"),
        CheckConstraint("processing_time_ms >= 0", name="nonnegative_duration"),
        Index("ix_scans_created_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    input_type: Mapped[str] = mapped_column(String(4))
    risk_score: Mapped[int]
    risk_level: Mapped[str] = mapped_column(String(8))
    processing_time_ms: Mapped[float]
    indicators: Mapped[list["Indicator"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", order_by="Indicator.id"
    )


class Indicator(Base):
    __tablename__ = "indicators"
    __table_args__ = (
        UniqueConstraint("scan_id", "rule_id", name="uq_indicator_scan_rule"),
        CheckConstraint("points BETWEEN 1 AND 100", name="valid_points"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"))
    rule_id: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(200))
    points: Mapped[int]
    scan: Mapped[Scan] = relationship(back_populates="indicators")
