import React, { useCallback, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus, RefreshCw, BookOpen, Headphones } from 'lucide-react';
import { clsx } from 'clsx';
import { Button } from '../Button';
import { Skeleton } from '../Skeleton';
import { ViewToggle, type ViewMode } from '../ViewToggle';
import { AuthorCard, AuthorRow, type AuthorStats } from '../../books/AuthorCard';
import { ActivityStrip } from '../../activity/ActivityStrip';
import { AddDialog } from '../add/AddDialog';
import { MEDIA, type MediaKind } from '../media/media';
import { useAuthors, useBooks, useAudioBooks, type Author } from '../../../hooks/useBooks';
import { useRunSearchMissing } from '../../../hooks/useBookActions';
import { usePageHeader, useGlobalSearch } from '../../layout/LayoutContext';

type AuthorFilter = 'all' | 'monitored' | 'has_wanted';

interface ExtendedAuthor extends Author {
  monitored?: boolean;
  image_url?: string;
}

interface AuthorWithStats {
  author: ExtendedAuthor;
  stats: AuthorStats;
  imageUrl?: string;
  monitored?: boolean;
}

interface MediaLibraryProps {
  media: MediaKind;
}

const GRID_CLASS =
  'grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8 gap-1';

/**
 * Author-centric Library (Readarr/Sonarr shape), parameterized over media.
 *
 * Functional redesign: a calm segmented filter bar that makes "what's here vs
 * what's wanted" obvious (counts on each segment), a grid ↔ list view toggle
 * (default grid of small covers), and one clear primary "Add" action. All data
 * wiring is unchanged — same hooks, same search-all-wanted, same Add dialog.
 */
export const MediaLibrary: React.FC<MediaLibraryProps> = ({ media }) => {
  const cfg = MEDIA[media];
  const audio = media === 'audio';
  const navigate = useNavigate();
  const { data: authorsData = [], isLoading: authorsLoading } = useAuthors();
  const { data: books = [], isLoading: booksLoading } = useBooks();
  const { data: audiobooks = [], isLoading: audioLoading } = useAudioBooks();
  const search = useGlobalSearch();

  const [filter, setFilter] = useState<AuthorFilter>('all');
  const [view, setView] = useState<ViewMode>('grid');
  const [addOpen, setAddOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const runSearchMissing = useRunSearchMissing();

  const authorsWithStats: AuthorWithStats[] = useMemo(() => {
    const list: AuthorWithStats[] = [];
    for (const author of authorsData) {
      const ext = author as ExtendedAuthor;
      const stats: AuthorStats = {
        total: 0,
        imported: 0,
        wanted: 0,
        downloading: 0,
        audiobooks: 0,
        audiobooksImported: 0,
        audiobooksWanted: 0,
      };
      for (const b of books) {
        if (b.author_id !== author.id) continue;
        stats.total++;
        if (b.status === 'imported') stats.imported++;
        else if (b.status === 'wanted') stats.wanted++;
        else if (b.status === 'downloading') stats.downloading++;
      }
      for (const b of audiobooks) {
        if (b.author_id !== author.id) continue;
        stats.audiobooks++;
        if (b.status === 'imported') stats.audiobooksImported++;
        else if (b.status === 'wanted') stats.audiobooksWanted++;
      }
      list.push({ author: ext, stats, imageUrl: ext.image_url, monitored: ext.monitored });
    }
    return list;
  }, [authorsData, books, audiobooks]);

  // For audio, an author "counts" only if they have ≥1 audiobook; mirror the
  // old AudiobooksMonitored scoping so book-only authors don't clutter /audio.
  const relevant = useMemo(
    () => (audio ? authorsWithStats.filter((a) => a.stats.audiobooks > 0) : authorsWithStats),
    [authorsWithStats, audio]
  );

  const wantedFor = useCallback(
    (a: AuthorWithStats) => (audio ? a.stats.audiobooksWanted : a.stats.wanted),
    [audio]
  );

  const monitoredCount = useMemo(
    () => relevant.filter((a) => a.monitored).length,
    [relevant]
  );
  const hasWantedCount = useMemo(
    () => relevant.filter((a) => wantedFor(a) > 0).length,
    [relevant, wantedFor]
  );

  const FILTERS: { id: AuthorFilter; label: string; count: number }[] = [
    { id: 'all', label: 'All', count: relevant.length },
    { id: 'monitored', label: 'Monitored', count: monitoredCount },
    { id: 'has_wanted', label: 'Has Wanted', count: hasWantedCount },
  ];

  const filtered = useMemo(() => {
    return relevant
      .filter((a) => {
        if (filter === 'monitored' && !a.monitored) return false;
        if (filter === 'has_wanted' && wantedFor(a) === 0) return false;
        if (search.trim() && !a.author.name.toLowerCase().includes(search.toLowerCase())) return false;
        return true;
      })
      .sort((a, b) => a.author.name.localeCompare(b.author.name));
  }, [relevant, filter, search, wantedFor]);

  const totalWanted = useMemo(
    () => relevant.reduce((acc, a) => acc + wantedFor(a), 0),
    [relevant, wantedFor]
  );

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3500);
  };

  const handleSearchAllWanted = () => {
    runSearchMissing.mutate(undefined, {
      onSuccess: (res) => showToast(res.note ?? `search_missing started — ${totalWanted} wanted queued`),
      onError: (err) => showToast(`Couldn't trigger: ${err.message}`),
    });
  };

  usePageHeader(
    {
      title: cfg.label,
      subtitle: `${relevant.length} authors · ${totalWanted} wanted`,
      actions: (
        <>
          <ViewToggle value={view} onChange={setView} />
          <Button
            variant="secondary"
            size="sm"
            icon={<RefreshCw size={13} />}
            onClick={handleSearchAllWanted}
            loading={runSearchMissing.isPending}
            disabled={totalWanted === 0}
            title={totalWanted === 0 ? 'Nothing in the wanted queue' : 'Re-run the indexer search for every wanted item'}
          >
            Search Wanted
          </Button>
          <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={() => setAddOpen(true)}>
            Add
          </Button>
        </>
      ),
    },
    [cfg.label, relevant.length, totalWanted, runSearchMissing.isPending, view]
  );

  const isLoading = authorsLoading || booksLoading || audioLoading;
  const EmptyIcon = audio ? Headphones : BookOpen;

  return (
    <>
      {toast && (
        <div className="mx-5 mt-3 px-3 py-2 rounded-md bg-accent/10 border border-accent/30 text-sm text-text-primary">
          {toast}
        </div>
      )}

      <ActivityStrip />

      {/* Filter segmented bar — counts make "what's here / wanted" obvious */}
      <div className="px-5 pt-4 pb-3 flex items-center gap-2 flex-wrap">
        <div className="inline-flex items-center rounded-md border border-border-strong overflow-hidden">
          {FILTERS.map((f, i) => (
            <button
              key={f.id}
              onClick={() => setFilter(f.id)}
              className={clsx(
                'inline-flex items-center gap-1.5 h-8 px-3 text-sm font-medium transition-colors duration-150',
                i > 0 && 'border-l border-border-strong',
                filter === f.id
                  ? 'bg-bg-elevated text-text-primary'
                  : 'text-text-secondary hover:text-text-primary hover:bg-bg-secondary'
              )}
            >
              {f.label}
              <span
                className={clsx(
                  'text-micro font-semibold tabular-nums px-1.5 py-0.5 rounded',
                  filter === f.id ? 'bg-bg-primary text-text-secondary' : 'bg-bg-elevated text-text-tertiary'
                )}
              >
                {f.count}
              </span>
            </button>
          ))}
        </div>
      </div>

      {/* Author content */}
      <div className="flex-1 overflow-y-auto px-5 pb-5">
        {isLoading ? (
          view === 'grid' ? (
            <div className={GRID_CLASS}>
              {Array.from({ length: 24 }).map((_, i) => (
                <div key={i} className="flex flex-col gap-2 p-2">
                  <Skeleton className="w-full rounded-md" style={{ aspectRatio: '2 / 3' }} />
                  <Skeleton className="h-3.5 w-3/4" />
                  <Skeleton className="h-3 w-1/2" />
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
              {Array.from({ length: 10 }).map((_, i) => (
                <div key={i} className="flex items-center gap-3 px-3 h-16 border-b border-border last:border-b-0">
                  <Skeleton className="w-10 h-14 rounded-[3px]" />
                  <Skeleton className="h-4 w-48" />
                  <div className="flex-1" />
                  <Skeleton className="h-3.5 w-16" />
                </div>
              ))}
            </div>
          )
        ) : filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-24 gap-3 text-center">
            <EmptyIcon size={36} className="text-text-tertiary opacity-40" />
            <p className="text-sm text-text-secondary max-w-sm">
              {relevant.length === 0
                ? `No ${audio ? 'audiobook ' : ''}authors yet.`
                : filter === 'has_wanted'
                ? `No authors with wanted ${cfg.noun} — everything you monitor has been imported.`
                : `No authors match the current filter${search ? ` and search “${search}”` : ''}.`}
            </p>
            {relevant.length === 0 && (
              <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={() => setAddOpen(true)}>
                Add {cfg.nounSingular}
              </Button>
            )}
          </div>
        ) : view === 'grid' ? (
          <div className={GRID_CLASS}>
            {filtered.map(({ author, stats, imageUrl, monitored }) => (
              <AuthorCard
                key={author.id}
                author={author}
                stats={stats}
                imageUrl={imageUrl}
                monitored={monitored}
                onClick={() => navigate(`/books/author/${author.id}`)}
              />
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
            {filtered.map(({ author, stats, imageUrl, monitored }) => (
              <AuthorRow
                key={author.id}
                author={author}
                stats={stats}
                imageUrl={imageUrl}
                monitored={monitored}
                onClick={() => navigate(`/books/author/${author.id}`)}
              />
            ))}
          </div>
        )}
      </div>

      <AddDialog isOpen={addOpen} onClose={() => setAddOpen(false)} defaultType={audio ? 'audiobooks' : 'books'} />
    </>
  );
};

export default MediaLibrary;
