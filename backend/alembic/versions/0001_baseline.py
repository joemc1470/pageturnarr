"""baseline schema

The initial migration. Its output is exactly the schema that
``Base.metadata.create_all`` produced before Alembic existed, so a
pre-Alembic production DB can be stamped at this revision and then carried
forward. Generated with ``render_as_batch`` so every index/constraint is
emitted the SQLite-safe way. Do not edit — add new migrations instead.

Revision ID: 0001
Revises:
Create Date: 2026-07-11

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('blocklist',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('guid', sa.String(length=1000), nullable=True),
    sa.Column('normalized_title', sa.String(length=500), nullable=True),
    sa.Column('release_title', sa.String(length=1000), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('blocklist', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_blocklist_guid'), ['guid'], unique=False)
        batch_op.create_index(batch_op.f('ix_blocklist_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_blocklist_normalized_title'), ['normalized_title'], unique=False)

    op.create_table('import_list_exclusions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('normalized_title', sa.String(length=1000), nullable=False),
    sa.Column('title', sa.String(length=1000), nullable=False),
    sa.Column('author', sa.String(length=500), nullable=True),
    sa.Column('external_id', sa.String(length=200), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('import_list_exclusions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_import_list_exclusions_external_id'), ['external_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_import_list_exclusions_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_import_list_exclusions_normalized_title'), ['normalized_title'], unique=False)

    op.create_table('indexers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('url', sa.String(length=2000), nullable=False),
    sa.Column('api_key', sa.String(length=500), nullable=True),
    sa.Column('api_path', sa.String(length=200), nullable=False),
    sa.Column('type', sa.Enum('newznab', 'torznab', 'rss', name='indexertype'), nullable=False),
    sa.Column('protocol', sa.Enum('usenet', 'torrent', name='indexerprotocol'), nullable=False),
    sa.Column('supports_books', sa.Boolean(), nullable=False),
    sa.Column('supports_audiobooks', sa.Boolean(), nullable=False),
    sa.Column('categories', sa.Text(), nullable=True),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('download_limit', sa.Integer(), nullable=False),
    sa.Column('seed_ratio', sa.Float(), nullable=True),
    sa.Column('last_rss_sync', sa.DateTime(), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('indexers', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_indexers_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_indexers_name'), ['name'], unique=True)

    op.create_table('notification_configs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('type', sa.Enum('discord', 'email', 'telegram', 'webhook', name='notificationtype'), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('config', sa.Text(), nullable=True),
    sa.Column('events', sa.String(length=200), server_default='grab,import,fail', nullable=False),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('notification_configs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_notification_configs_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_notification_configs_name'), ['name'], unique=False)
        batch_op.create_index(batch_op.f('ix_notification_configs_type'), ['type'], unique=False)

    op.create_table('quality_profiles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('media_kind', sa.Enum('book', 'audio', 'both', name='mediakind'), nullable=False),
    sa.Column('cutoff', sa.String(length=50), nullable=True),
    sa.Column('upgrade_allowed', sa.Boolean(), nullable=False),
    sa.Column('is_default', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('quality_profiles', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_quality_profiles_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_quality_profiles_is_default'), ['is_default'], unique=False)
        batch_op.create_index(batch_op.f('ix_quality_profiles_media_kind'), ['media_kind'], unique=False)
        batch_op.create_index(batch_op.f('ix_quality_profiles_name'), ['name'], unique=True)

    op.create_table('settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('key', sa.String(length=200), nullable=False),
    sa.Column('value', sa.Text(), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('section', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('settings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_settings_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_settings_key'), ['key'], unique=True)
        batch_op.create_index(batch_op.f('ix_settings_section'), ['section'], unique=False)

    op.create_table('authors',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=500), nullable=False),
    sa.Column('sort_name', sa.String(length=500), nullable=True),
    sa.Column('biography', sa.Text(), nullable=True),
    sa.Column('image_url', sa.String(length=2000), nullable=True),
    sa.Column('openlibrary_id', sa.String(length=100), nullable=True),
    sa.Column('goodreads_id', sa.String(length=100), nullable=True),
    sa.Column('wikipedia_url', sa.String(length=2000), nullable=True),
    sa.Column('path', sa.String(length=2000), nullable=True),
    sa.Column('quality_profile_id', sa.Integer(), nullable=True),
    sa.Column('monitored', sa.Boolean(), nullable=False),
    sa.Column('monitor_media_types', sa.String(length=100), server_default='books', nullable=False),
    sa.Column('last_synced_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['quality_profile_id'], ['quality_profiles.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('authors', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_authors_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_authors_name'), ['name'], unique=False)
        batch_op.create_index(batch_op.f('ix_authors_openlibrary_id'), ['openlibrary_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_authors_quality_profile_id'), ['quality_profile_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_authors_sort_name'), ['sort_name'], unique=False)

    op.create_table('import_lists',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('type', sa.Enum('openlibrary_list', 'openlibrary_subject', 'pageturnarr_instance', name='importlisttype'), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('source_config', sa.Text(), nullable=True),
    sa.Column('monitor', sa.Enum('all', 'none', name='importlistmonitor'), nullable=False),
    sa.Column('quality_profile_id', sa.Integer(), nullable=True),
    sa.Column('auto_add', sa.Boolean(), nullable=False),
    sa.Column('media_types', sa.String(length=100), server_default='books', nullable=False),
    sa.Column('last_synced_at', sa.DateTime(), nullable=True),
    sa.Column('last_sync_status', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['quality_profile_id'], ['quality_profiles.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('import_lists', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_import_lists_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_import_lists_name'), ['name'], unique=True)
        batch_op.create_index(batch_op.f('ix_import_lists_quality_profile_id'), ['quality_profile_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_import_lists_type'), ['type'], unique=False)

    op.create_table('quality_profile_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('profile_id', sa.Integer(), nullable=False),
    sa.Column('quality', sa.String(length=50), nullable=False),
    sa.Column('allowed', sa.Boolean(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('media_kind', sa.Enum('book', 'audio', 'both', name='mediakind'), nullable=False),
    sa.ForeignKeyConstraint(['profile_id'], ['quality_profiles.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('profile_id', 'quality', name='uq_profile_quality')
    )
    with op.batch_alter_table('quality_profile_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_quality_profile_items_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_quality_profile_items_profile_id'), ['profile_id'], unique=False)

    op.create_table('audiobooks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=1000), nullable=False),
    sa.Column('sort_title', sa.String(length=1000), nullable=True),
    sa.Column('author_id', sa.Integer(), nullable=True),
    sa.Column('narrator', sa.String(length=500), nullable=True),
    sa.Column('duration_seconds', sa.Integer(), nullable=True),
    sa.Column('abridged', sa.Boolean(), nullable=False),
    sa.Column('chapter_count', sa.Integer(), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('cover_url', sa.String(length=2000), nullable=True),
    sa.Column('publisher', sa.String(length=500), nullable=True),
    sa.Column('publish_date', sa.Date(), nullable=True),
    sa.Column('language', sa.String(length=10), nullable=True),
    sa.Column('genres', sa.Text(), nullable=True),
    sa.Column('rating', sa.Float(), nullable=True),
    sa.Column('ratings_count', sa.Integer(), nullable=True),
    sa.Column('asin', sa.String(length=20), nullable=True),
    sa.Column('isbn_13', sa.String(length=20), nullable=True),
    sa.Column('audible_id', sa.String(length=100), nullable=True),
    sa.Column('openlibrary_id', sa.String(length=100), nullable=True),
    sa.Column('status', sa.Enum('wanted', 'downloading', 'imported', 'missing', 'unmonitored', name='audiobookstatus'), nullable=False),
    sa.Column('monitored', sa.Boolean(), nullable=False),
    sa.Column('path', sa.String(length=2000), nullable=True),
    sa.Column('file_size', sa.Integer(), nullable=True),
    sa.Column('format', sa.String(length=20), nullable=True),
    sa.Column('bitrate', sa.Integer(), nullable=True),
    sa.Column('quality', sa.String(length=50), nullable=True),
    sa.Column('quality_profile_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['authors.id'], ),
    sa.ForeignKeyConstraint(['quality_profile_id'], ['quality_profiles.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('audiobooks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_audiobooks_asin'), ['asin'], unique=True)
        batch_op.create_index(batch_op.f('ix_audiobooks_audible_id'), ['audible_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_audiobooks_author_id'), ['author_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_audiobooks_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_audiobooks_quality_profile_id'), ['quality_profile_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_audiobooks_sort_title'), ['sort_title'], unique=False)
        batch_op.create_index(batch_op.f('ix_audiobooks_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_audiobooks_title'), ['title'], unique=False)

    op.create_table('books',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=1000), nullable=False),
    sa.Column('sort_title', sa.String(length=1000), nullable=True),
    sa.Column('author_id', sa.Integer(), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('cover_url', sa.String(length=2000), nullable=True),
    sa.Column('publisher', sa.String(length=500), nullable=True),
    sa.Column('publish_date', sa.Date(), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=True),
    sa.Column('language', sa.String(length=10), nullable=True),
    sa.Column('genres', sa.Text(), nullable=True),
    sa.Column('rating', sa.Float(), nullable=True),
    sa.Column('ratings_count', sa.Integer(), nullable=True),
    sa.Column('isbn_10', sa.String(length=20), nullable=True),
    sa.Column('isbn_13', sa.String(length=20), nullable=True),
    sa.Column('openlibrary_id', sa.String(length=100), nullable=True),
    sa.Column('goodreads_id', sa.String(length=100), nullable=True),
    sa.Column('google_books_id', sa.String(length=100), nullable=True),
    sa.Column('status', sa.Enum('wanted', 'downloading', 'imported', 'missing', 'unmonitored', name='bookstatus'), nullable=False),
    sa.Column('monitored', sa.Boolean(), nullable=False),
    sa.Column('path', sa.String(length=2000), nullable=True),
    sa.Column('file_size', sa.Integer(), nullable=True),
    sa.Column('quality', sa.String(length=50), nullable=True),
    sa.Column('quality_profile_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['authors.id'], ),
    sa.ForeignKeyConstraint(['quality_profile_id'], ['quality_profiles.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('books', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_books_author_id'), ['author_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_isbn_10'), ['isbn_10'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_isbn_13'), ['isbn_13'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_openlibrary_id'), ['openlibrary_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_quality_profile_id'), ['quality_profile_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_sort_title'), ['sort_title'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_books_title'), ['title'], unique=False)

    op.create_table('downloads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('type', sa.Enum('book', 'audiobook', name='downloadtype'), nullable=False),
    sa.Column('book_id', sa.Integer(), nullable=True),
    sa.Column('audiobook_id', sa.Integer(), nullable=True),
    sa.Column('title', sa.String(length=1000), nullable=False),
    sa.Column('indexer', sa.String(length=200), nullable=True),
    sa.Column('nzb_id', sa.String(length=500), nullable=True),
    sa.Column('guid', sa.String(length=500), nullable=True),
    sa.Column('nzb_url', sa.String(length=2000), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=True),
    sa.Column('downloader', sa.String(length=50), nullable=True),
    sa.Column('downloader_id', sa.String(length=500), nullable=True),
    sa.Column('sab_send_attempts', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('queued', 'downloading', 'completed', 'failed', 'importing', 'imported', 'removed', name='downloadstatus'), nullable=False),
    sa.Column('progress', sa.Float(), nullable=False),
    sa.Column('download_speed', sa.Float(), nullable=True),
    sa.Column('eta_seconds', sa.Integer(), nullable=True),
    sa.Column('output_path', sa.String(length=2000), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('is_manual', sa.Boolean(), nullable=False),
    sa.Column('started_at', sa.DateTime(), nullable=True),
    sa.Column('completed_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['audiobook_id'], ['audiobooks.id'], ),
    sa.ForeignKeyConstraint(['book_id'], ['books.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('downloads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_downloads_audiobook_id'), ['audiobook_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_downloads_book_id'), ['book_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_downloads_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_downloads_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_downloads_type'), ['type'], unique=False)

    op.create_table('editions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('book_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=1000), nullable=True),
    sa.Column('format', sa.Enum('epub', 'mobi', 'pdf', 'azw3', 'djvu', 'fb2', 'cbr', 'cbz', 'other', name='editionformat'), nullable=False),
    sa.Column('publisher', sa.String(length=500), nullable=True),
    sa.Column('publish_date', sa.Date(), nullable=True),
    sa.Column('language', sa.String(length=10), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=True),
    sa.Column('isbn_10', sa.String(length=20), nullable=True),
    sa.Column('isbn_13', sa.String(length=20), nullable=True),
    sa.Column('openlibrary_edition_id', sa.String(length=100), nullable=True),
    sa.Column('path', sa.String(length=2000), nullable=True),
    sa.Column('file_size', sa.Integer(), nullable=True),
    sa.Column('is_primary', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['book_id'], ['books.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('editions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_editions_book_id'), ['book_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_editions_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_editions_isbn_10'), ['isbn_10'], unique=False)
        batch_op.create_index(batch_op.f('ix_editions_isbn_13'), ['isbn_13'], unique=False)
        batch_op.create_index(batch_op.f('ix_editions_openlibrary_edition_id'), ['openlibrary_edition_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('editions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_editions_openlibrary_edition_id'))
        batch_op.drop_index(batch_op.f('ix_editions_isbn_13'))
        batch_op.drop_index(batch_op.f('ix_editions_isbn_10'))
        batch_op.drop_index(batch_op.f('ix_editions_id'))
        batch_op.drop_index(batch_op.f('ix_editions_book_id'))

    op.drop_table('editions')
    with op.batch_alter_table('downloads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_downloads_type'))
        batch_op.drop_index(batch_op.f('ix_downloads_status'))
        batch_op.drop_index(batch_op.f('ix_downloads_id'))
        batch_op.drop_index(batch_op.f('ix_downloads_book_id'))
        batch_op.drop_index(batch_op.f('ix_downloads_audiobook_id'))

    op.drop_table('downloads')
    with op.batch_alter_table('books', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_books_title'))
        batch_op.drop_index(batch_op.f('ix_books_status'))
        batch_op.drop_index(batch_op.f('ix_books_sort_title'))
        batch_op.drop_index(batch_op.f('ix_books_quality_profile_id'))
        batch_op.drop_index(batch_op.f('ix_books_openlibrary_id'))
        batch_op.drop_index(batch_op.f('ix_books_isbn_13'))
        batch_op.drop_index(batch_op.f('ix_books_isbn_10'))
        batch_op.drop_index(batch_op.f('ix_books_id'))
        batch_op.drop_index(batch_op.f('ix_books_author_id'))

    op.drop_table('books')
    with op.batch_alter_table('audiobooks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audiobooks_title'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_status'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_sort_title'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_quality_profile_id'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_id'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_author_id'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_audible_id'))
        batch_op.drop_index(batch_op.f('ix_audiobooks_asin'))

    op.drop_table('audiobooks')
    with op.batch_alter_table('quality_profile_items', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_quality_profile_items_profile_id'))
        batch_op.drop_index(batch_op.f('ix_quality_profile_items_id'))

    op.drop_table('quality_profile_items')
    with op.batch_alter_table('import_lists', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_import_lists_type'))
        batch_op.drop_index(batch_op.f('ix_import_lists_quality_profile_id'))
        batch_op.drop_index(batch_op.f('ix_import_lists_name'))
        batch_op.drop_index(batch_op.f('ix_import_lists_id'))

    op.drop_table('import_lists')
    with op.batch_alter_table('authors', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_authors_sort_name'))
        batch_op.drop_index(batch_op.f('ix_authors_quality_profile_id'))
        batch_op.drop_index(batch_op.f('ix_authors_openlibrary_id'))
        batch_op.drop_index(batch_op.f('ix_authors_name'))
        batch_op.drop_index(batch_op.f('ix_authors_id'))

    op.drop_table('authors')
    with op.batch_alter_table('settings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_settings_section'))
        batch_op.drop_index(batch_op.f('ix_settings_key'))
        batch_op.drop_index(batch_op.f('ix_settings_id'))

    op.drop_table('settings')
    with op.batch_alter_table('quality_profiles', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_quality_profiles_name'))
        batch_op.drop_index(batch_op.f('ix_quality_profiles_media_kind'))
        batch_op.drop_index(batch_op.f('ix_quality_profiles_is_default'))
        batch_op.drop_index(batch_op.f('ix_quality_profiles_id'))

    op.drop_table('quality_profiles')
    with op.batch_alter_table('notification_configs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_notification_configs_type'))
        batch_op.drop_index(batch_op.f('ix_notification_configs_name'))
        batch_op.drop_index(batch_op.f('ix_notification_configs_id'))

    op.drop_table('notification_configs')
    with op.batch_alter_table('indexers', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_indexers_name'))
        batch_op.drop_index(batch_op.f('ix_indexers_id'))

    op.drop_table('indexers')
    with op.batch_alter_table('import_list_exclusions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_import_list_exclusions_normalized_title'))
        batch_op.drop_index(batch_op.f('ix_import_list_exclusions_id'))
        batch_op.drop_index(batch_op.f('ix_import_list_exclusions_external_id'))

    op.drop_table('import_list_exclusions')
    with op.batch_alter_table('blocklist', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_blocklist_normalized_title'))
        batch_op.drop_index(batch_op.f('ix_blocklist_id'))
        batch_op.drop_index(batch_op.f('ix_blocklist_guid'))

    op.drop_table('blocklist')
