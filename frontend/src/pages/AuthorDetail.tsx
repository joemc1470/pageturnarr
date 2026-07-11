import React, { useMemo, useState } from 'react';
import { errorMessage } from '../utils/errorMessage';
import { useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  User,
  Eye,
  EyeOff,
  RefreshCw,
  Trash2,
  BookOpen,
  Headphones,
  ArrowDownAZ,
} from 'lucide-react';
import { clsx } from 'clsx';
import { Button } from '../components/shared/Button';
import { Skeleton } from '../components/shared/Skeleton';
import { Cover } from '../components/shared/Cover';
import { ViewToggle, type ViewMode } from '../components/shared/ViewToggle';
import { MediaListRow } from '../components/shared/media/MediaListRow';
import { MediaCard } from '../components/shared/media/MediaCard';
import { MediaDetail } from '../components/shared/media/MediaDetail';
import type { MediaItem } from '../components/shared/media/media';
import { ActivityStrip } from '../components/activity/ActivityStrip';
import { usePageHeader } from '../components/layout/LayoutContext';
import {
  applyFilters,
  DEFAULT_FILTER,
  type BookSortMode,
  type FilterState,
} from '../utils/bookFilters';
import {
  useBooks,
  useAudioBooks,
  type Book,
  type AudioBook,
} from '../hooks/useBooks';
import {
  useDeleteBook,
  useToggleMonitorBook,
  useSearchAndGrabBook,
  useSendToKindle,
  useDeleteAudiobook,
  useToggleMonitorAudiobook,
  useSearchAndGrabAudiobook,
  useRunSearchMissing,
} from '../hooks/useBookActions';
import {
  useAuthor,
  useToggleMonitorAuthor,
  useDeleteAuthor,
} from '../hooks/useAuthorActions';

type Tab = 'books' | 'audiobooks';

const GRID_CLASS =
  'grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8 gap-1';

export const AuthorDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const authorId = id ? parseInt(id, 10) : null;
  const navigate = useNavigate();

  const { data: author, isLoading: authorLoading } = useAuthor(authorId);
  const { data: allBooks = [] } = useBooks();
  const { data: allAudio = [] } = useAudioBooks();

  const books = useMemo(
    () => allBooks.filter((b) => b.author_id === authorId),
    [allBooks, authorId]
  );
  const audiobooks = useMemo(
    () => allAudio.filter((b) => b.author_id === authorId),
    [allAudio, authorId]
  );

  // Default tab = whichever side has more entries; books wins ties.
  const initialTab: Tab = audiobooks.length > books.length ? 'audiobooks' : 'books';
  const [tab, setTab] = useState<Tab>(initialTab);
  const [view, setView] = useState<ViewMode>('grid');
  const [selectedBook, setSelectedBook] = useState<Book | null>(null);
  const [selectedAudio, setSelectedAudio] = useState<AudioBook | null>(null);
  const [pendingId, setPendingId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [confirmDeleteAuthor, setConfirmDeleteAuthor] = useState(false);
  const [bioExpanded, setBioExpanded] = useState(false);
  const [filter, setFilter] = useState<FilterState>(DEFAULT_FILTER);

  const filteredBooks = useMemo(() => applyFilters(books, filter), [books, filter]);
  const filteredAudio = useMemo(() => applyFilters(audiobooks, filter), [audiobooks, filter]);
  const hiddenBookCount = books.length - filteredBooks.length;
  const hiddenAudioCount = audiobooks.length - filteredAudio.length;

  const deleteBook = useDeleteBook();
  const toggleBook = useToggleMonitorBook();
  const grabBook = useSearchAndGrabBook();
  const sendKindle = useSendToKindle();
  const deleteAudio = useDeleteAudiobook();
  const toggleAudio = useToggleMonitorAudiobook();
  const grabAudio = useSearchAndGrabAudiobook();
  const toggleAuthor = useToggleMonitorAuthor();
  const deleteAuthor = useDeleteAuthor();
  const runSearchMissing = useRunSearchMissing();

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 6000);
  };

  const wantedBooks = books.filter((b) => b.status === 'wanted').length;
  const wantedAudio = audiobooks.filter((b) => b.status === 'wanted').length;
  const importedBooks = books.filter((b) => b.status === 'imported').length;
  const importedAudio = audiobooks.filter((b) => b.status === 'imported').length;
  const totalWanted = wantedBooks + wantedAudio;

  const handleToggleAuthor = () => {
    if (!author) return;
    toggleAuthor.mutate(
      { authorId: author.id, monitored: !author.monitored },
      {
        onSuccess: (res) =>
          showToast(res.monitored ? `Now monitoring ${author.name}` : `Stopped monitoring ${author.name}`),
        onError: (e) => showToast(`Failed: ${e.message}`),
      }
    );
  };

  const handleDeleteAuthor = () => {
    if (!author) return;
    if (!confirmDeleteAuthor) {
      setConfirmDeleteAuthor(true);
      setTimeout(() => setConfirmDeleteAuthor(false), 4000);
      return;
    }
    deleteAuthor.mutate(author.id, {
      onSuccess: () => navigate('/books'),
      onError: (e) => showToast(`Delete failed: ${e.message}`),
    });
  };

  const handleSearchAllWanted = () => {
    runSearchMissing.mutate(undefined, {
      onSuccess: (res) =>
        showToast(res.note ?? `Search started — ${totalWanted} wanted queued`),
      onError: (e) => showToast(`Couldn't trigger: ${e.message}`),
    });
  };

  // Per-book handlers — same shape as BooksMonitored, scoped here.
  const onSearchBook = (book: Book) => {
    setPendingId(book.id);
    grabBook.mutate(book.id, {
      onSuccess: (res) => {
        if (res.grabbed) {
          showToast(`✓ Grabbed "${res.title}" — sent to SAB, watch the activity strip`);
        } else if (res.reason === 'no_results') {
          showToast(`⚠ No indexer hits for "${book.title}" — try editing the title or skip this one`);
        } else {
          showToast('⚠ Got results but no NZB URL — check backend logs');
        }
      },
      onError: (e) => showToast(`✗ Search failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  const onToggleBook = (book: Book) => {
    setPendingId(book.id);
    toggleBook.mutate(
      { bookId: book.id, monitored: !(book.monitored ?? true) },
      {
        onSuccess: () =>
          showToast(book.monitored === false ? `Monitoring "${book.title}"` : `Stopped monitoring "${book.title}"`),
        onError: (e) => showToast(`Toggle failed: ${e.message}`),
        onSettled: () => setPendingId(null),
      }
    );
  };

  const onSendKindle = (book: Book) => {
    setPendingId(book.id);
    sendKindle.mutate(book.id, {
      onSuccess: (res) => showToast(`Sent "${res.title}" → ${res.to} (${res.format})`),
      onError: (e: unknown) => {
        const detail = errorMessage(e, 'Send failed');
        showToast(`Kindle send failed: ${detail}`);
      },
      onSettled: () => setPendingId(null),
    });
  };

  const onDeleteBook = (book: Book) => {
    setPendingId(book.id);
    deleteBook.mutate(book.id, {
      onSuccess: () => showToast(`Removed "${book.title}"`),
      onError: (e) => showToast(`Remove failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  const onSearchAudio = (book: AudioBook) => {
    setPendingId(book.id);
    grabAudio.mutate(book.id, {
      onSuccess: (res) => {
        if (res.grabbed) {
          showToast(`✓ Grabbed "${res.title}" — sent to SAB, watch the activity strip`);
        } else if (res.reason === 'no_results') {
          showToast(`⚠ No indexer hits for "${book.title}" — try editing the title or skip this one`);
        } else {
          showToast('⚠ Got results but no NZB URL — check backend logs');
        }
      },
      onError: (e) => showToast(`✗ Search failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  const onToggleAudio = (book: AudioBook) => {
    setPendingId(book.id);
    toggleAudio.mutate(
      { id: book.id, monitored: !(book.monitored ?? true) },
      {
        onSuccess: () =>
          showToast(book.monitored === false ? `Monitoring "${book.title}"` : `Stopped monitoring "${book.title}"`),
        onError: (e) => showToast(`Toggle failed: ${e.message}`),
        onSettled: () => setPendingId(null),
      }
    );
  };

  const onDeleteAudio = (book: AudioBook) => {
    setPendingId(book.id);
    deleteAudio.mutate(book.id, {
      onSuccess: () => showToast(`Removed "${book.title}"`),
      onError: (e) => showToast(`Remove failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  // Drive the ONE shared header. The rich avatar/bio/action block stays as
  // scrolling content below; the TopBar just gets the author's name + counts.
  usePageHeader(
    {
      title: author?.name ?? 'Author',
      subtitle: author
        ? `${importedBooks + importedAudio}/${books.length + audiobooks.length} imported · ${totalWanted} wanted`
        : undefined,
    },
    [author?.name, importedBooks, importedAudio, books.length, audiobooks.length, totalWanted]
  );

  if (authorLoading) {
    return (
      <>
        <div className="px-6 py-6 flex gap-5 items-start">
          <Skeleton className="w-32 h-48 rounded-md flex-shrink-0" />
          <div className="flex-1 flex flex-col gap-3 pt-1">
            <Skeleton className="h-7 w-64" />
            <Skeleton className="h-3 w-48" />
            <Skeleton className="h-3 w-full max-w-xl" />
            <Skeleton className="h-3 w-3/4 max-w-lg" />
            <div className="flex gap-2 mt-1">
              <Skeleton className="h-8 w-32 rounded-md" />
              <Skeleton className="h-8 w-36 rounded-md" />
            </div>
          </div>
        </div>
        <div className="px-6">
          <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="flex items-center gap-3 px-3 h-16 border-b border-border last:border-b-0">
                <Skeleton className="w-10 h-14 rounded-[3px]" />
                <Skeleton className="h-4 w-48" />
                <div className="flex-1" />
                <Skeleton className="h-3.5 w-16" />
              </div>
            ))}
          </div>
        </div>
      </>
    );
  }

  if (!author) {
    return (
      <div className="flex flex-col items-center justify-center flex-1 gap-3">
        <User size={40} className="text-text-tertiary opacity-30" />
        <p className="text-sm text-text-tertiary">Author not found.</p>
        <Button variant="secondary" size="sm" onClick={() => navigate('/books')}>
          Back to Library
        </Button>
      </div>
    );
  }

  const ext = author as typeof author & { image_url?: string; biography?: string };

  const tabCount = tab === 'books' ? books.length : audiobooks.length;
  const filteredCount = tab === 'books' ? filteredBooks.length : filteredAudio.length;
  const hiddenCount = tab === 'books' ? hiddenBookCount : hiddenAudioCount;

  const TABS: { id: Tab; label: string; count: number; dot: string }[] = [
    { id: 'books', label: 'Books', count: books.length, dot: 'bg-accent' },
    { id: 'audiobooks', label: 'Audiobooks', count: audiobooks.length, dot: 'bg-audio' },
  ];

  return (
    <>
      {/* Author header */}
      <div className="border-b border-border">
        <div className="px-6 pt-4 pb-2">
          <button
            onClick={() => navigate('/books')}
            className="inline-flex items-center gap-1.5 text-xs text-text-tertiary hover:text-text-primary transition-colors duration-150"
          >
            <ArrowLeft size={12} /> Back to Authors
          </button>
        </div>
        <div className="px-6 py-4 flex gap-5 items-start">
          <Cover
            src={ext.image_url}
            alt={author.name}
            kind="author"
            className="w-32 h-48 rounded-md"
          />
          <div className="flex-1 min-w-0 flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-page-title font-semibold text-text-primary tracking-tight">{author.name}</h1>
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary">
                <span
                  className={clsx(
                    'w-1.5 h-1.5 rounded-full flex-shrink-0',
                    author.monitored ? 'bg-accent-green' : 'bg-text-tertiary'
                  )}
                />
                {author.monitored ? 'Monitored' : 'Not monitored'}
              </span>
            </div>
            <div className="text-xs text-text-tertiary flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
              <span className="inline-flex items-center gap-1">
                <BookOpen size={11} /> {importedBooks}/{books.length} books
              </span>
              <span className="inline-flex items-center gap-1">
                <Headphones size={11} className="text-audio" /> {importedAudio}/{audiobooks.length} audiobooks
              </span>
              {totalWanted > 0 && <span className="text-accent font-medium">{totalWanted} wanted</span>}
            </div>
            {ext.biography && (
              <div className="max-w-3xl">
                <p
                  className={clsx(
                    'text-xs text-text-secondary whitespace-pre-line leading-relaxed',
                    !bioExpanded && 'line-clamp-3'
                  )}
                >
                  {ext.biography.replace(/\[\d+\]:.*$/gm, '').trim()}
                </p>
                {ext.biography.length > 220 && (
                  <button
                    onClick={() => setBioExpanded((v) => !v)}
                    className="text-xs text-accent hover:underline mt-1"
                  >
                    {bioExpanded ? 'Show less' : 'Show more'}
                  </button>
                )}
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                variant="primary"
                size="sm"
                icon={author.monitored ? <EyeOff size={13} /> : <Eye size={13} />}
                onClick={handleToggleAuthor}
                loading={toggleAuthor.isPending}
              >
                {author.monitored ? 'Stop Monitoring' : 'Start Monitoring'}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                icon={<RefreshCw size={13} />}
                onClick={handleSearchAllWanted}
                loading={runSearchMissing.isPending}
                disabled={totalWanted === 0}
                title={totalWanted === 0 ? 'Nothing wanted for this author' : 'Re-run the indexer search for every wanted title'}
              >
                Search Wanted ({totalWanted})
              </Button>
              <Button
                variant="destructive"
                size="sm"
                icon={<Trash2 size={13} />}
                onClick={handleDeleteAuthor}
                loading={deleteAuthor.isPending}
              >
                {confirmDeleteAuthor ? 'Click again to confirm' : 'Remove Author'}
              </Button>
            </div>
          </div>
        </div>
      </div>

      {toast && (
        <div className="mx-6 mt-3 px-3 py-2 rounded-md bg-accent/10 border border-accent/30 text-sm text-text-primary">
          {toast}
        </div>
      )}

      <ActivityStrip />

      {/* Tab switch (books / audiobooks) + view toggle */}
      <div className="px-6 pt-4 pb-3 flex items-center gap-2 flex-wrap">
        <div className="inline-flex items-center rounded-md border border-border-strong overflow-hidden">
          {TABS.map((t, i) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={clsx(
                'inline-flex items-center gap-1.5 h-8 px-3 text-sm font-medium transition-colors duration-150',
                i > 0 && 'border-l border-border-strong',
                tab === t.id
                  ? 'bg-bg-elevated text-text-primary'
                  : 'text-text-secondary hover:text-text-primary hover:bg-bg-secondary'
              )}
            >
              <span className={clsx('w-1.5 h-1.5 rounded-full flex-shrink-0', t.dot)} />
              {t.label}
              <span
                className={clsx(
                  'text-micro font-semibold tabular-nums px-1.5 py-0.5 rounded',
                  tab === t.id ? 'bg-bg-primary text-text-secondary' : 'bg-bg-elevated text-text-tertiary'
                )}
              >
                {t.count}
              </span>
            </button>
          ))}
        </div>

        <div className="ml-auto">
          <ViewToggle value={view} onChange={setView} />
        </div>
      </div>

      {/* Filter + sort toolbar — applies to whichever tab is showing */}
      {(books.length > 0 || audiobooks.length > 0) && (
        <div className="px-6 pb-3 flex items-center gap-2 flex-wrap text-xs">
          <button
            onClick={() => setFilter((f) => ({ ...f, showForeign: !f.showForeign }))}
            className={clsx(
              'inline-flex items-center h-7 px-2.5 rounded-md font-medium border transition-colors duration-150',
              !filter.showForeign
                ? 'border-border-strong bg-bg-elevated text-text-primary'
                : 'border-border text-text-secondary hover:text-text-primary hover:bg-bg-elevated'
            )}
            title="Hide titles in non-Latin scripts (Hebrew, Cyrillic, CJK, etc.)"
          >
            English only
          </button>
          <button
            onClick={() => setFilter((f) => ({ ...f, showCollections: !f.showCollections }))}
            className={clsx(
              'inline-flex items-center h-7 px-2.5 rounded-md font-medium border transition-colors duration-150',
              !filter.showCollections
                ? 'border-border-strong bg-bg-elevated text-text-primary'
                : 'border-border text-text-secondary hover:text-text-primary hover:bg-bg-elevated'
            )}
            title="Hide omnibuses, trilogies, and box sets"
          >
            No collections
          </button>
          <div className="ml-auto flex items-center gap-2">
            <ArrowDownAZ size={13} className="text-text-tertiary" />
            <select
              value={filter.sort}
              onChange={(e) => setFilter((f) => ({ ...f, sort: e.target.value as BookSortMode }))}
              className="appearance-none bg-bg-tertiary text-text-primary rounded-md border border-border text-xs h-7 pl-2.5 pr-7 cursor-pointer transition-colors duration-150 focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent"
            >
              <option value="year_desc">Year (newest)</option>
              <option value="year_asc">Year (oldest)</option>
              <option value="title_asc">Title A → Z</option>
              <option value="title_desc">Title Z → A</option>
            </select>
            <span className="text-text-tertiary tabular-nums whitespace-nowrap">
              {filteredCount} of {tabCount}
              {hiddenCount > 0 && (
                <span className="ml-1 text-text-tertiary/70">({hiddenCount} hidden)</span>
              )}
            </span>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-6 pb-5">
        {tab === 'books' ? (
          books.length === 0 ? (
            <div className="text-center py-12 text-text-tertiary text-sm max-w-2xl mx-auto">
              No books for this author. Monitoring an author seeds their bibliography from OpenLibrary —
              if this list is empty, the author was added without seed_bibliography or has no works in OL.
            </div>
          ) : filteredBooks.length === 0 ? (
            <div className="text-center py-12 text-text-tertiary text-sm">
              All {books.length} books filtered out — try toggling "English only" or "No collections" off.
            </div>
          ) : (
            <TitleCollection
              items={filteredBooks}
              media="book"
              view={view}
              onClick={(b) => setSelectedBook(b as Book)}
              onSearchNow={(b) => onSearchBook(b as Book)}
              onToggleMonitor={(b) => onToggleBook(b as Book)}
              onRemove={(b) => onDeleteBook(b as Book)}
              onSendToKindle={onSendKindle}
              pendingId={pendingId}
            />
          )
        ) : audiobooks.length === 0 ? (
          <div className="text-center py-12 text-text-tertiary text-sm">
            No audiobooks for this author yet.
          </div>
        ) : filteredAudio.length === 0 ? (
          <div className="text-center py-12 text-text-tertiary text-sm">
            All {audiobooks.length} audiobooks filtered out — try toggling the filters off.
          </div>
        ) : (
          <TitleCollection
            items={filteredAudio}
            media="audio"
            view={view}
            onClick={(b) => setSelectedAudio(b as AudioBook)}
            onSearchNow={(b) => onSearchAudio(b as AudioBook)}
            onToggleMonitor={(b) => onToggleAudio(b as AudioBook)}
            onRemove={(b) => onDeleteAudio(b as AudioBook)}
            pendingId={pendingId}
          />
        )}
      </div>

      <MediaDetail media="book" item={selectedBook} isOpen={!!selectedBook} onClose={() => setSelectedBook(null)} />
      <MediaDetail media="audio" item={selectedAudio} isOpen={!!selectedAudio} onClose={() => setSelectedAudio(null)} />
    </>
  );
};

/**
 * The author's titles in the active view: a grid of small covers (default) or
 * a panelled list of actionable rows. List rows carry the inline per-item
 * actions; grid covers open the detail modal (which has its own search + grab).
 */
const TitleCollection: React.FC<{
  items: MediaItem[];
  media: 'book' | 'audio';
  view: ViewMode;
  onClick: (item: MediaItem) => void;
  onSearchNow: (item: MediaItem) => void;
  onToggleMonitor: (item: MediaItem) => void;
  onRemove: (item: MediaItem) => void;
  onSendToKindle?: (book: Book) => void;
  pendingId: number | null;
}> = ({ items, media, view, onClick, onSearchNow, onToggleMonitor, onRemove, onSendToKindle, pendingId }) => {
  if (view === 'grid') {
    return (
      <div className={GRID_CLASS}>
        {items.map((item) => (
          <MediaCard key={item.id} item={item} media={media} onClick={onClick} />
        ))}
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
      {items.map((item) => (
        <MediaListRow
          key={item.id}
          media={media}
          item={item}
          onClick={onClick}
          onSearchNow={onSearchNow}
          onToggleMonitor={onToggleMonitor}
          onRemove={onRemove}
          onSendToKindle={onSendToKindle}
          pendingActionId={pendingId}
        />
      ))}
    </div>
  );
};

export default AuthorDetail;
