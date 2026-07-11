from datetime import datetime, date
from pydantic import field_serializer, BaseModel, ConfigDict, Field
from app.models.book import BookStatus
from app.models.audiobook import AudiobookStatus
from app.models.download import DownloadStatus, DownloadType
from app.models.edition import EditionFormat
from app.models.indexer import IndexerType, IndexerProtocol
from app.models.quality_profile import MediaKind
from app.models.import_list import ImportListType, ImportListMonitor
from app.models.notification import NotificationType


class AuthorBase(BaseModel):
    name: str
    sort_name: str | None = None
    biography: str | None = None
    image_url: str | None = None
    openlibrary_id: str | None = None
    monitored: bool = True
    quality_profile_id: int | None = None


class AuthorCreate(AuthorBase):
    pass


class AuthorResponse(AuthorBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime


class BookBase(BaseModel):
    title: str
    description: str | None = None
    cover_url: str | None = None
    publisher: str | None = None
    publish_date: date | None = None
    page_count: int | None = None
    language: str | None = None
    isbn_13: str | None = None
    status: BookStatus = BookStatus.wanted
    monitored: bool = True
    quality_profile_id: int | None = None


class BookCreate(BookBase):
    author_id: int | None = None
    # Optional: if author_id is not provided, upsert an Author row by name
    # and link it. Used by the "Add to Library" flow where we only have the
    # author string from metadata search.
    author_name: str | None = None


class BookResponse(BookBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author_id: int | None = None
    path: str | None = None
    file_size: int | None = None
    quality: str | None = None  # current on-disk quality (set at import)
    created_at: datetime
    updated_at: datetime


class AudiobookBase(BaseModel):
    title: str
    narrator: str | None = None
    duration_seconds: int | None = None
    abridged: bool = False
    description: str | None = None
    cover_url: str | None = None
    publisher: str | None = None
    publish_date: date | None = None
    language: str | None = None
    asin: str | None = None
    status: AudiobookStatus = AudiobookStatus.wanted
    monitored: bool = True
    path: str | None = None
    quality_profile_id: int | None = None


class AudiobookCreate(AudiobookBase):
    author_id: int | None = None
    author_name: str | None = None


class AudiobookResponse(AudiobookBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author_id: int | None = None
    path: str | None = None
    file_size: int | None = None
    format: str | None = None
    quality: str | None = None  # current on-disk quality (set at import)
    created_at: datetime
    updated_at: datetime


class EditionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    book_id: int
    format: EditionFormat
    publisher: str | None = None
    isbn_13: str | None = None
    is_primary: bool = False


class DownloadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: DownloadType
    title: str
    status: DownloadStatus
    progress: float
    size_bytes: int | None = None
    download_speed: float | None = None
    eta_seconds: int | None = None
    indexer: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


SECRET_MASK = "********"


class IndexerBase(BaseModel):
    name: str
    url: str
    api_key: str | None = None
    type: IndexerType = IndexerType.newznab
    protocol: IndexerProtocol = IndexerProtocol.usenet
    enabled: bool = True
    priority: int = 25


class IndexerCreate(IndexerBase):
    pass


class IndexerResponse(IndexerBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    # api_path doubles as the Prowlarr sentinel ("__prowlarr__") the UI
    # uses to render/edit the right indexer kind — omitting it made
    # Prowlarr rows appear (and save!) as plain Newznab.
    api_path: str = "/api"
    categories: str | None = None

    @field_serializer("api_key")
    def _mask_api_key(self, v: str | None) -> str | None:
        # Never echo stored indexer keys back to clients; the UI treats
        # the mask sentinel as "unchanged" on save.
        return SECRET_MASK if v else None

    supports_books: bool
    supports_audiobooks: bool
    last_error: str | None = None
    created_at: datetime


class SettingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    key: str
    value: str | None = None
    description: str | None = None
    section: str | None = None


# ── Quality profiles ────────────────────────────────────────────────────


class QualityItemBase(BaseModel):
    quality: str
    allowed: bool = True
    position: int = 0
    media_kind: MediaKind = MediaKind.book


class QualityItemResponse(QualityItemBase):
    model_config = ConfigDict(from_attributes=True)
    id: int


class QualityProfileBase(BaseModel):
    name: str
    media_kind: MediaKind = MediaKind.book
    cutoff: str | None = None
    upgrade_allowed: bool = True
    is_default: bool = False


class QualityProfileCreate(QualityProfileBase):
    # Ordered ladder. If omitted on create, the router seeds a sensible
    # default ladder for the media_kind (all qualities allowed, best-first).
    items: list[QualityItemBase] | None = None


class QualityProfileUpdate(BaseModel):
    """PATCH body — every field optional. `items`, when present, REPLACES
    the whole ladder (simplest correct semantics for an ordered list)."""
    name: str | None = None
    media_kind: MediaKind | None = None
    cutoff: str | None = None
    upgrade_allowed: bool | None = None
    is_default: bool | None = None
    items: list[QualityItemBase] | None = None


class QualityProfileResponse(QualityProfileBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    items: list[QualityItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SearchResult(BaseModel):
    """External metadata search result (not yet in DB)"""
    source: str  # openlibrary, google_books, audible
    external_id: str
    title: str
    author: str | None = None
    description: str | None = None
    cover_url: str | None = None
    publish_date: date | None = None
    isbn_13: str | None = None
    asin: str | None = None
    narrator: str | None = None
    duration_seconds: int | None = None
    page_count: int | None = None
    language: str | None = None


class SystemStatus(BaseModel):
    status: str
    version: str
    db_connected: bool
    books_count: int
    audiobooks_count: int
    downloads_active: int
    disk_free_gb: float | None = None
    uptime_seconds: float | None = None


class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    per_page: int
    pages: int


# ── Calendar / upcoming releases ─────────────────────────────────────────


class CalendarItem(BaseModel):
    """One dated release in the calendar window."""
    id: int
    media: str  # "book" | "audiobook"
    title: str
    author: str | None = None
    author_id: int | None = None
    release_date: date
    status: str  # the entity's own status (wanted/imported/...)
    # "has-file" when the item is imported (on disk), else "missing".
    file_status: str
    monitored: bool
    cover_url: str | None = None


class CalendarResponse(BaseModel):
    start: date
    end: date
    count: int
    items: list[CalendarItem]


# ── Import lists ─────────────────────────────────────────────────────────


class ImportListBase(BaseModel):
    name: str
    type: ImportListType
    enabled: bool = True
    # Source-specific settings (keys depend on `type` — see ImportListType).
    source_config: dict = Field(default_factory=dict)
    monitor: ImportListMonitor = ImportListMonitor.all
    quality_profile_id: int | None = None
    auto_add: bool = True
    media_types: list[str] = Field(default_factory=lambda: ["books"])


class ImportListCreate(ImportListBase):
    pass


class ImportListUpdate(BaseModel):
    """PATCH body — every field optional."""
    name: str | None = None
    type: ImportListType | None = None
    enabled: bool | None = None
    source_config: dict | None = None
    monitor: ImportListMonitor | None = None
    quality_profile_id: int | None = None
    auto_add: bool | None = None
    media_types: list[str] | None = None


class ImportListResponse(ImportListBase):
    id: int
    last_synced_at: datetime | None = None
    last_sync_status: str | None = None
    created_at: datetime
    updated_at: datetime


class ImportListSyncResult(BaseModel):
    """Summary of one import-list sync run."""
    import_list_id: int
    name: str
    resolved: int          # works the source returned
    added_books: int
    added_audiobooks: int
    excluded: int          # skipped because on the exclusion list
    already_present: int   # skipped because already in library
    auto_add: bool         # echoes whether adds were actually written
    error: str | None = None


class ImportListExclusionCreate(BaseModel):
    title: str
    author: str | None = None
    external_id: str | None = None


class ImportListExclusionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    normalized_title: str
    author: str | None = None
    external_id: str | None = None
    created_at: datetime


# ── Notification channels ────────────────────────────────────────────────


class NotificationBase(BaseModel):
    name: str
    type: NotificationType
    enabled: bool = True
    # Channel-specific delivery settings (keys depend on `type`).
    config: dict = Field(default_factory=dict)
    # Which events fire this channel. Subset of grab/import/fail.
    events: list[str] = Field(default_factory=lambda: ["grab", "import", "fail"])


class NotificationCreate(NotificationBase):
    pass


class NotificationUpdate(BaseModel):
    name: str | None = None
    type: NotificationType | None = None
    enabled: bool | None = None
    config: dict | None = None
    events: list[str] | None = None


class NotificationResponse(NotificationBase):
    id: int
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime


class NotificationTestResult(BaseModel):
    notification_id: int
    type: NotificationType
    ok: bool
    detail: str | None = None
