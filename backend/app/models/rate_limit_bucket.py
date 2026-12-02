"""RateLimitBucket model — persistent, distributed rate-limiting counters in MySQL/SQLite."""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.database import Base


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"

    bucket_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    window_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        Index("ix_rate_limit_buckets_expires_at", "expires_at"),
    )

    def __repr__(self) -> str:
        return f"<RateLimitBucket(key='{self.bucket_key}', hit_count={self.hit_count})>"
