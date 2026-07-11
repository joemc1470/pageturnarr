# Import all models here to ensure they are registered with SQLAlchemy's
# class registry before Base.metadata.create_all() is called.
# This is required for relationship resolution (e.g. Book.editions -> Edition).

from app.models.author import Author  # noqa: F401
from app.models.book import Book, BookStatus  # noqa: F401
from app.models.edition import Edition, EditionFormat  # noqa: F401
from app.models.audiobook import Audiobook  # noqa: F401
from app.models.download import Download, DownloadStatus, DownloadType  # noqa: F401
from app.models.indexer import Indexer  # noqa: F401
from app.models.setting import Setting  # noqa: F401
from app.models.blocklist import BlocklistEntry  # noqa: F401
from app.models.quality_profile import (  # noqa: F401
    QualityProfile,
    QualityProfileItem,
    MediaKind,
)
from app.models.import_list import (  # noqa: F401
    ImportList,
    ImportListExclusion,
    ImportListType,
    ImportListMonitor,
)
from app.models.notification import (  # noqa: F401
    NotificationConfig,
    NotificationType,
)

__all__ = [
    "Author",
    "Book",
    "BookStatus",
    "Edition",
    "EditionFormat",
    "Audiobook",
    "Download",
    "DownloadStatus",
    "DownloadType",
    "Indexer",
    "Setting",
    "BlocklistEntry",
    "QualityProfile",
    "QualityProfileItem",
    "MediaKind",
    "ImportList",
    "ImportListExclusion",
    "ImportListType",
    "ImportListMonitor",
    "NotificationConfig",
    "NotificationType",
]
