import enum
from datetime import datetime
from sqlalchemy import String, Boolean, Integer, DateTime, Enum, func, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class IndexerType(str, enum.Enum):
    newznab = "newznab"
    torznab = "torznab"
    rss = "rss"


class IndexerProtocol(str, enum.Enum):
    usenet = "usenet"
    torrent = "torrent"


class Indexer(Base):
    __tablename__ = "indexers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    url: Mapped[str] = mapped_column(String(2000))
    api_key: Mapped[str | None] = mapped_column(String(500))
    api_path: Mapped[str] = mapped_column(String(200), default="/api")

    type: Mapped[IndexerType] = mapped_column(Enum(IndexerType), default=IndexerType.newznab)
    protocol: Mapped[IndexerProtocol] = mapped_column(
        Enum(IndexerProtocol), default=IndexerProtocol.usenet
    )

    # Capabilities
    supports_books: Mapped[bool] = mapped_column(Boolean, default=True)
    supports_audiobooks: Mapped[bool] = mapped_column(Boolean, default=True)
    categories: Mapped[str | None] = mapped_column(Text)  # JSON array of category IDs

    # Settings
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    priority: Mapped[int] = mapped_column(Integer, default=25)
    download_limit: Mapped[int] = mapped_column(Integer, default=0)  # 0 = unlimited
    seed_ratio: Mapped[float | None] = mapped_column()  # for torrents

    # Health
    last_rss_sync: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
