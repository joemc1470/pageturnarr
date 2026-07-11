import React, { useMemo, useState } from 'react';
import { CheckCircle2, RefreshCw, Search } from 'lucide-react';
import { clsx } from 'clsx';
import { Button } from '../Button';
import { Skeleton } from '../Skeleton';
import { ViewToggle, type ViewMode } from '../ViewToggle';
import { MediaListRow } from '../media/MediaListRow';
import { MediaCard } from '../media/MediaCard';
import { MediaDetail } from '../media/MediaDetail';
import { MEDIA, type MediaItem, type MediaKind } from '../media/media';
import { ActivityStrip } from '../../activity/ActivityStrip';
import { useAuthors } from '../../../hooks/useBooks';
import {
  useMediaItems,
  useToggleMonitorMedia,
  useDeleteMedia,
  useSearchAndGrabMedia,
  useSendToKindle,
} from '../../../hooks/useMedia';
import { useRunSearchMissing } from '../../../hooks/useBookActions';
import { usePageHeader, useGlobalSearch } from '../../layout/LayoutContext';
import type { Book } from '../../../hooks/useBooks';
import { errorMessage } from '../../../utils/errorMessage';

type WantedFilter = 'actionable' | 'wanted' | 'missing';

const GRID_CLASS =
  'grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8 gap-1';

interface MediaWantedProps {
  media: MediaKind;
}

/**
 * The REAL Wanted/Missing view: a flat list of monitored items that have no
 * file yet — the actionable download queue (Radarr/Sonarr "Wanted").
 *
 * Functional redesign (matches Library): a calm segmented status filter with
 * counts and a grid ↔ list view toggle. List is the default — it carries the
 * inline per-row actions (Search-&-Grab, monitor toggle, Send-to-Kindle) that
 * make this screen actionable. Grid is a scan view; clicking a cover opens the
 * detail modal, which has its own indexer-search + Grab. Header keeps the one
 * primary "Search All Wanted" action. All data wiring is unchanged.
 */
export const MediaWanted: React.FC<MediaWantedProps> = ({ media }) => {
  const cfg = MEDIA[media];
  const { data: items = [], isLoading } = useMediaItems(media);
  const { data: authorsData = [] } = useAuthors();
  const search = useGlobalSearch();

  const [filter, setFilter] = useState<WantedFilter>('actionable');
  const [view, setView] = useState<ViewMode>('list');
  const [selected, setSelected] = useState<MediaItem | null>(null);
  const [pendingId, setPendingId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const toggle = useToggleMonitorMedia(media);
  const del = useDeleteMedia(media);
  const grab = useSearchAndGrabMedia(media);
  const sendKindle = useSendToKindle();
  const runSearchMissing = useRunSearchMissing();

  const authorMap = useMemo(() => {
    const map: Record<number, string> = {};
    for (const a of authorsData) map[a.id] = a.name;
    return map;
  }, [authorsData]);

  // Every monitored + no-file item, enriched with author + search-filtered.
  // We treat 'wanted' and 'missing' as "no file"; 'imported'/'downloading' out.
  const actionable = useMemo(() => {
    return items
      .filter((b) => b.monitored !== false)
      .filter((b) => b.status === 'wanted' || b.status === 'missing')
      .map((b) => ({ ...b, author: b.author || authorMap[b.author_id ?? 0] || 'Unknown Author' }))
      .filter((b) => {
        if (!search.trim()) return true;
        const q = search.toLowerCase();
        return b.title.toLowerCase().includes(q) || b.author.toLowerCase().includes(q);
      });
  }, [items, search, authorMap]);

  const statusCounts = useMemo(
    () => ({
      actionable: actionable.length,
      wanted: actionable.filter((b) => b.status === 'wanted').length,
      missing: actionable.filter((b) => b.status === 'missing').length,
    }),
    [actionable]
  );

  const FILTERS: { id: WantedFilter; label: string; count: number }[] = [
    { id: 'actionable', label: 'All Actionable', count: statusCounts.actionable },
    { id: 'wanted', label: 'Wanted', count: statusCounts.wanted },
    { id: 'missing', label: 'Missing', count: statusCounts.missing },
  ];

  const queue = useMemo(() => {
    return actionable
      .filter((b) => (filter === 'actionable' ? true : b.status === filter))
      .sort((a, b) => {
        const ay = parseInt(a.publish_date ?? '0') || a.year || 0;
        const by = parseInt(b.publish_date ?? '0') || b.year || 0;
        return by - ay || a.title.localeCompare(b.title);
      });
  }, [actionable, filter]);

  // Total ignores the search box — it's the real backend "wanted" backlog the
  // header's Search-All button will trigger.
  const totalActionable = useMemo(
    () =>
      items.filter(
        (b) => b.monitored !== false && (b.status === 'wanted' || b.status === 'missing')
      ).length,
    [items]
  );

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 6000);
  };

  const handleSearchAll = () => {
    runSearchMissing.mutate(undefined, {
      onSuccess: (res) => showToast(res.note ?? `search_missing started — ${totalActionable} queued`),
      onError: (e) => showToast(`Couldn't trigger: ${e.message}`),
    });
  };

  const onSearchNow = (item: MediaItem) => {
    setPendingId(item.id);
    grab.mutate(item.id, {
      onSuccess: (res) => {
        if (res.grabbed) showToast(`✓ Grabbed "${res.title}" — sent to SAB, watch the activity strip`);
        else if (res.reason === 'no_results')
          showToast(`⚠ No indexer hits for "${item.title}" — try editing the title or skip this one`);
        else showToast('⚠ Got results but no NZB URL — check backend logs');
      },
      onError: (e) => showToast(`✗ Search failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  const onToggle = (item: MediaItem) => {
    setPendingId(item.id);
    const next = !(item.monitored ?? true);
    toggle.run(item, next, {
      onSuccess: () =>
        showToast(next ? `Monitoring "${item.title}"` : `Stopped monitoring "${item.title}"`),
      onError: (e) => showToast(`Toggle failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  const onRemove = (item: MediaItem) => {
    setPendingId(item.id);
    del.mutate(item.id, {
      onSuccess: () => showToast(`Removed "${item.title}"`),
      onError: (e) => showToast(`Remove failed: ${e.message}`),
      onSettled: () => setPendingId(null),
    });
  };

  const onSendKindle = (book: Book) => {
    setPendingId(book.id);
    sendKindle.mutate(book.id, {
      onSuccess: (res) => showToast(`Sent "${res.title}" → ${res.to} (${res.format})`),
      onError: (e: unknown) => showToast(`Kindle send failed: ${errorMessage(e, 'Send failed')}`),
      onSettled: () => setPendingId(null),
    });
  };

  usePageHeader(
    {
      title: `Wanted ${cfg.label}`,
      subtitle: `${totalActionable} ${cfg.noun} need a file`,
      actions: (
        <>
          <ViewToggle value={view} onChange={setView} />
          <Button
            variant="primary"
            size="sm"
            icon={<RefreshCw size={13} />}
            onClick={handleSearchAll}
            loading={runSearchMissing.isPending}
            disabled={totalActionable === 0}
            title={totalActionable === 0 ? 'Nothing in the wanted queue' : 'Re-run the indexer search for every wanted item'}
          >
            Search All Wanted
          </Button>
        </>
      ),
    },
    [cfg.label, cfg.noun, totalActionable, runSearchMissing.isPending, view]
  );

  return (
    <>
      {toast && (
        <div className="mx-5 mt-3 px-3 py-2 rounded-md bg-accent/10 border border-accent/30 text-sm text-text-primary">
          {toast}
        </div>
      )}

      <ActivityStrip />

      {/* Status filter — segmented, with counts (matches Library) */}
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

      <div className="flex-1 overflow-y-auto px-5 pb-5">
        {isLoading ? (
          view === 'grid' ? (
            <div className={GRID_CLASS}>
              {Array.from({ length: 18 }).map((_, i) => (
                <div key={i} className="flex flex-col gap-2 p-2">
                  <Skeleton className="w-full rounded-md" style={{ aspectRatio: '2 / 3' }} />
                  <Skeleton className="h-3.5 w-3/4" />
                  <Skeleton className="h-3 w-1/2" />
                </div>
              ))}
            </div>
          ) : (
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
          )
        ) : queue.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 gap-3 text-center">
            <CheckCircle2 size={40} className="text-accent-green opacity-40" />
            <p className="text-sm text-text-secondary">
              {totalActionable === 0
                ? `Nothing wanted — every monitored ${cfg.nounSingular} has a file.`
                : `No ${cfg.noun} match this filter${search ? ` and search “${search}”` : ''}.`}
            </p>
            {totalActionable === 0 && (
              <p className="text-xs text-text-tertiary inline-flex items-center gap-1">
                <Search size={11} /> Add more from the Library to fill the queue.
              </p>
            )}
          </div>
        ) : view === 'grid' ? (
          <div className={GRID_CLASS}>
            {queue.map((item) => (
              <MediaCard key={item.id} item={item} media={media} onClick={setSelected} />
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
            {queue.map((item) => (
              <MediaListRow
                key={item.id}
                media={media}
                item={item}
                onClick={setSelected}
                onSearchNow={onSearchNow}
                onToggleMonitor={onToggle}
                onRemove={onRemove}
                onSendToKindle={media === 'book' ? onSendKindle : undefined}
                pendingActionId={pendingId}
              />
            ))}
          </div>
        )}
      </div>

      <MediaDetail media={media} item={selected} isOpen={!!selected} onClose={() => setSelected(null)} />
    </>
  );
};

export default MediaWanted;
