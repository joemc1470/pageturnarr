import React, { useState, useMemo } from 'react';
import {
  Search,
  BookOpen,
  Headphones,
  Plus,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  User,
  AlertTriangle,
} from 'lucide-react';
import { clsx } from 'clsx';
import { Button } from '../Button';
import { Input } from '../Input';
import { Table } from '../Table';
import { Cover } from '../Cover';
import { Skeleton } from '../Skeleton';
import { ProfileSelect } from '../ProfileSelect';
import {
  useSearchOpenLibrary,
  useAddBook,
  useAddAudiobook,
  useSearchAuthors,
  useAddAuthor,
  type OpenLibraryResult,
  type OpenLibraryAuthorResult,
} from '../../../hooks/useAddToLibrary';

type LibraryType = 'books' | 'audiobooks' | 'authors';

function coverUrl(cover_i?: number, size: 'S' | 'M' | 'L' = 'M') {
  if (!cover_i) return null;
  return `https://covers.openlibrary.org/b/id/${cover_i}-${size}.jpg`;
}

/** Quiet media-type tag, mirroring Activity's TypePill. Book = neutral, audio
 *  = violet tint, author = blue tint. Restrained: tint on the label only. */
const KindTag: React.FC<{ kind: LibraryType }> = ({ kind }) => (
  <span
    className={clsx(
      'flex-shrink-0 text-micro font-medium px-1.5 py-0.5 rounded border',
      kind === 'audiobooks'
        ? 'text-audio border-audio/30 bg-audio/5'
        : kind === 'authors'
        ? 'text-accent border-accent/30 bg-accent/5'
        : 'text-text-secondary border-border-strong bg-bg-tertiary'
    )}
  >
    {kind === 'audiobooks' ? 'Audio' : kind === 'authors' ? 'Author' : 'Book'}
  </span>
);

/**
 * Restrained segmented control — the calm grouped-button pattern shared with
 * ViewToggle and the Library filter bar. The active segment fills with the
 * neutral elevated surface (NOT the accent — accent is reserved for primary
 * actions). Optional per-segment count chip, optional leading icon.
 */
interface SegmentOption<T extends string> {
  id: T;
  label: string;
  icon?: React.ReactNode;
  count?: number;
}
function Segmented<T extends string>({
  options,
  value,
  onChange,
  size = 'md',
  'aria-label': ariaLabel,
}: {
  options: SegmentOption<T>[];
  value: T;
  onChange: (id: T) => void;
  size?: 'sm' | 'md';
  'aria-label'?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className="inline-flex items-center rounded-md border border-border-strong overflow-hidden"
    >
      {options.map((o, i) => {
        const active = value === o.id;
        return (
          <button
            key={o.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(o.id)}
            className={clsx(
              'inline-flex items-center gap-1.5 font-medium transition-colors duration-150',
              size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-8 px-3 text-sm',
              i > 0 && 'border-l border-border-strong',
              active
                ? 'bg-bg-elevated text-text-primary'
                : 'text-text-secondary hover:text-text-primary hover:bg-bg-secondary'
            )}
          >
            {o.icon}
            {o.label}
            {o.count !== undefined && o.count > 0 && (
              <span
                className={clsx(
                  'text-micro font-semibold tabular-nums px-1.5 py-0.5 rounded',
                  active ? 'bg-bg-primary text-text-secondary' : 'bg-bg-elevated text-text-tertiary'
                )}
              >
                {o.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

interface AddPanelProps {
  /** Which tab to open on first render. */
  defaultType?: LibraryType;
  /**
   * Called after an author is monitored (the seed flow). The page version
   * navigates into the author; the dialog version closes + navigates.
   */
  onAuthorAdded?: (authorId: number) => void;
  /** Compact paddings + smaller result list, for the dialog. */
  compact?: boolean;
}

/** Shared grid template so the results header + rows stay column-aligned.
 *  cover · title · meta · action. */
const RESULT_GRID = '40px minmax(0,2.2fr) minmax(0,1.4fr) 92px';
const AUTHOR_GRID = '40px minmax(0,2.4fr) minmax(0,1fr) 110px';

/**
 * THE canonical Add-to-Library surface. Searches OpenLibrary for books,
 * audiobooks, or authors and adds/monitors them. Previously this logic was
 * triplicated: the /add page plus an embedded panel inside each Monitored
 * page. Now /add and <AddDialog> both render this one component.
 *
 * Functional redesign: matches the Library/Activity language exactly — a calm
 * segmented type toggle (neutral active surface, not colored fills), the shared
 * Input + primary Button search, a token Select for the quality profile, and
 * real Table rows with small Cover thumbnails, a quiet media tag, and one clear
 * Add action. Loading shows skeleton rows; empty/error are always-present. No
 * pills, no glass, no spring — just fast, scannable adding. All data wiring is
 * unchanged: same hooks, same payloads, same author-seed flow.
 */
export const AddPanel: React.FC<AddPanelProps> = ({
  defaultType = 'books',
  onAuthorAdded,
  compact = false,
}) => {
  const [query, setQuery] = useState('');
  const [type, setType] = useState<LibraryType>(defaultType);
  const [searchBy, setSearchBy] = useState<'title' | 'author'>('title');
  const [searched, setSearched] = useState(false);
  const [addedKeys, setAddedKeys] = useState<Set<string>>(new Set());
  const [page, setPage] = useState(1);
  const perPage = compact ? 12 : 20;
  // Quality profile applied to everything added in this session. null =>
  // backend default for the media kind. Kept separately per kind so toggling
  // tabs doesn't carry a book profile onto an audiobook (their ladders differ).
  const [bookProfileId, setBookProfileId] = useState<number | null>(null);
  const [audioProfileId, setAudioProfileId] = useState<number | null>(null);

  const searchMutation = useSearchOpenLibrary();
  const searchAuthorsMutation = useSearchAuthors();
  const addBookMutation = useAddBook();
  const addAudiobookMutation = useAddAudiobook();
  const addAuthorMutation = useAddAuthor();
  const [authorMonitorType, setAuthorMonitorType] = useState<'books' | 'audiobooks' | 'both'>('both');
  const [lastAddAuthor, setLastAddAuthor] = useState<null | {
    name: string;
    seeded: number;
    seeded_audiobooks: number;
    already_present: number;
    media_types: string[];
  }>(null);

  const handleSearch = () => {
    if (!query.trim()) return;
    setSearched(true);
    setPage(1);
    setLastAddAuthor(null);
    if (type === 'authors') {
      searchAuthorsMutation.mutate({ query });
    } else {
      searchMutation.mutate({ query, type, searchBy });
    }
  };

  const handleAdd = (r: OpenLibraryResult) => {
    const cover = r.cover_url ?? coverUrl(r.cover_i, 'L') ?? undefined;
    const author = r.author_name?.[0] ?? 'Unknown Author';
    const isbn = r.isbn?.[0];
    const publisher = r.publisher?.[0];
    const onSuccess = () => setAddedKeys((prev) => new Set([...prev, r.key]));

    if (type === 'audiobooks') {
      addAudiobookMutation.mutate(
        {
          title: r.title,
          author,
          year: r.first_publish_year,
          cover_url: cover,
          publisher,
          monitored: true,
          quality_profile_id: audioProfileId,
        },
        { onSuccess }
      );
    } else {
      addBookMutation.mutate(
        {
          title: r.title,
          author,
          year: r.first_publish_year,
          isbn,
          cover_url: cover,
          publisher,
          pages: r.number_of_pages_median,
          monitored: true,
          quality_profile_id: bookProfileId,
        },
        { onSuccess }
      );
    }
  };

  const handleAddAuthor = (a: OpenLibraryAuthorResult) => {
    const media_types =
      authorMonitorType === 'both'
        ? ['books', 'audiobooks']
        : authorMonitorType === 'audiobooks'
        ? ['audiobooks']
        : ['books'];
    addAuthorMutation.mutate(
      { olid: a.olid, monitored: true, seed_bibliography: true, media_types },
      {
        onSuccess: (res) => {
          setAddedKeys((prev) => new Set([...prev, a.olid]));
          setLastAddAuthor({
            name: res.author.name,
            seeded: res.seeded,
            seeded_audiobooks: res.seeded_audiobooks,
            already_present: res.already_present,
            media_types: res.author.media_types,
          });
          onAuthorAdded?.(res.author.id);
        },
      }
    );
  };

  const allResults = useMemo<OpenLibraryResult[]>(
    () => (type === 'authors' ? [] : searchMutation.data ?? []),
    [searchMutation.data, type]
  );
  const allAuthorResults = useMemo<OpenLibraryAuthorResult[]>(
    () => (type === 'authors' ? searchAuthorsMutation.data ?? [] : []),
    [searchAuthorsMutation.data, type]
  );
  const loading = type === 'authors' ? searchAuthorsMutation.isPending : searchMutation.isPending;
  const adding =
    addBookMutation.isPending || addAudiobookMutation.isPending || addAuthorMutation.isPending;
  const searchError = type === 'authors' ? searchAuthorsMutation.error : searchMutation.error;

  const totalPages = Math.ceil(allResults.length / perPage);
  const results = useMemo(
    () => allResults.slice((page - 1) * perPage, page * perPage),
    [allResults, page, perPage]
  );

  const coverKind = type === 'audiobooks' ? 'audio' : type === 'authors' ? 'author' : 'book';

  const pagination =
    totalPages > 1 ? (
      <div className="flex items-center gap-1.5">
        <button
          onClick={() => setPage((p) => Math.max(1, p - 1))}
          disabled={page <= 1}
          aria-label="Previous page"
          className="p-1.5 rounded-md border border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated disabled:opacity-30 disabled:cursor-not-allowed transition-colors duration-150"
        >
          <ChevronLeft size={15} />
        </button>
        {Array.from({ length: totalPages }, (_, i) => i + 1).map((p) => (
          <button
            key={p}
            onClick={() => setPage(p)}
            aria-current={p === page ? 'page' : undefined}
            className={clsx(
              'w-7 h-7 rounded-md text-xs font-medium tabular-nums transition-colors duration-150',
              p === page
                ? 'bg-accent text-white'
                : 'border border-border-strong text-text-tertiary hover:text-text-primary hover:bg-bg-elevated'
            )}
          >
            {p}
          </button>
        ))}
        <button
          onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
          disabled={page >= totalPages}
          aria-label="Next page"
          className="p-1.5 rounded-md border border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated disabled:opacity-30 disabled:cursor-not-allowed transition-colors duration-150"
        >
          <ChevronRight size={15} />
        </button>
      </div>
    ) : null;

  // Skeleton result rows during a search — keeps the layout from jumping.
  const loadingRows = (template: string, rows: number) => (
    <Table.Root>
      {Array.from({ length: rows }).map((_, i) => (
        <Table.Row key={i} template={template}>
          <Table.Cell>
            <Skeleton className="w-10 h-14 rounded-[3px]" />
          </Table.Cell>
          <Table.Cell>
            <Skeleton className="h-4 w-40" />
          </Table.Cell>
          <Table.Cell>
            <Skeleton className="h-3.5 w-28" />
          </Table.Cell>
          <Table.Cell align="right">
            <Skeleton className="h-7 w-16 ml-auto rounded-md" />
          </Table.Cell>
        </Table.Row>
      ))}
    </Table.Root>
  );

  return (
    <div className={clsx('flex flex-col gap-5', compact ? '' : 'max-w-3xl')}>
      {/* Type toggle — calm segmented control, neutral active surface */}
      <Segmented<LibraryType>
        aria-label="What to add"
        value={type}
        onChange={setType}
        options={[
          { id: 'books', label: 'Books', icon: <BookOpen size={14} /> },
          { id: 'audiobooks', label: 'Audiobooks', icon: <Headphones size={14} /> },
          { id: 'authors', label: 'Authors', icon: <User size={14} /> },
        ]}
      />

      {/* Author intro — what monitoring an author does */}
      {type === 'authors' && (
        <p className="text-sm text-text-secondary leading-relaxed -mt-1">
          Add an author to monitor their entire bibliography. PageTurnarr pulls their catalog from
          OpenLibrary, marks every work as wanted, and checks daily for new releases.
        </p>
      )}

      {/* Search bar + secondary toggles */}
      <div className="flex flex-col gap-3">
        <div className="flex gap-3">
          <Input
            className="flex-1"
            placeholder={
              type === 'authors'
                ? 'Search for an author (e.g. Andy Weir)…'
                : `Search by ${searchBy} for ${type === 'audiobooks' ? 'an audiobook' : 'a book'}…`
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
            icon={<Search size={15} />}
          />
          <Button
            variant="primary"
            icon={<Search size={15} />}
            loading={loading}
            onClick={handleSearch}
            disabled={!query.trim()}
          >
            Search
          </Button>
        </div>

        {/* Search-by toggle — books / audiobooks only */}
        {type !== 'authors' && (
          <div className="flex items-center gap-2.5">
            <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary">
              Search by
            </span>
            <Segmented<'title' | 'author'>
              size="sm"
              aria-label="Search field"
              value={searchBy}
              onChange={setSearchBy}
              options={[
                { id: 'title', label: 'Title' },
                { id: 'author', label: 'Author' },
              ]}
            />
          </div>
        )}

        {/* Author monitor-for toggle */}
        {type === 'authors' && (
          <div className="flex items-center gap-2.5">
            <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary">
              Monitor for
            </span>
            <Segmented<'books' | 'audiobooks' | 'both'>
              size="sm"
              aria-label="Monitor for media type"
              value={authorMonitorType}
              onChange={setAuthorMonitorType}
              options={[
                { id: 'books', label: 'Books', icon: <BookOpen size={12} /> },
                { id: 'audiobooks', label: 'Audiobooks', icon: <Headphones size={12} /> },
                { id: 'both', label: 'Both' },
              ]}
            />
          </div>
        )}

        {/* Quality profile — applied to everything added below. Authors seed via
            their own flow + inherit the kind default, so this is books/audio only. */}
        {type !== 'authors' && (
          <div className="flex items-center gap-2.5">
            <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary whitespace-nowrap">
              Quality profile
            </span>
            <ProfileSelect
              className="w-56"
              mediaKind={type === 'audiobooks' ? 'audio' : 'book'}
              value={type === 'audiobooks' ? audioProfileId : bookProfileId}
              onChange={(id) =>
                type === 'audiobooks' ? setAudioProfileId(id) : setBookProfileId(id)
              }
            />
          </div>
        )}
      </div>

      {/* Error */}
      {searchError && (
        <div className="rounded-lg border border-accent-red/30 bg-accent-red/5 px-4 py-3 flex items-start gap-2.5">
          <AlertTriangle size={16} className="text-accent-red flex-shrink-0 mt-0.5" />
          <div className="min-w-0">
            <p className="text-sm font-medium text-accent-red">Search failed</p>
            <p className="text-xs text-text-tertiary mt-0.5">{searchError.message}</p>
          </div>
        </div>
      )}

      {/* Author add confirmation */}
      {lastAddAuthor && (
        <div className="rounded-lg border border-accent-green/30 bg-accent-green/5 px-4 py-3 flex items-start gap-2.5">
          <CheckCircle2 size={16} className="text-accent-green flex-shrink-0 mt-0.5" />
          <p className="text-sm text-text-secondary">
            <span className="font-medium text-text-primary">{lastAddAuthor.name}</span> is now monitored
            for {lastAddAuthor.media_types.join(' + ')}. Seeded{' '}
            {lastAddAuthor.seeded > 0 &&
              `${lastAddAuthor.seeded} new book${lastAddAuthor.seeded !== 1 ? 's' : ''}`}
            {lastAddAuthor.seeded > 0 && lastAddAuthor.seeded_audiobooks > 0 && ' and '}
            {lastAddAuthor.seeded_audiobooks > 0 &&
              `${lastAddAuthor.seeded_audiobooks} new audiobook${
                lastAddAuthor.seeded_audiobooks !== 1 ? 's' : ''
              }`}
            {lastAddAuthor.seeded === 0 && lastAddAuthor.seeded_audiobooks === 0 && 'no new works'}
            {lastAddAuthor.already_present > 0 &&
              ` (${lastAddAuthor.already_present} already in your library)`}
            .
          </p>
        </div>
      )}

      {/* Author results */}
      {type === 'authors' && searched && (
        <div className="flex flex-col gap-3">
          {!loading && !searchError && (
            <p className="text-sm text-text-tertiary tabular-nums">
              {allAuthorResults.length} author{allAuthorResults.length !== 1 ? 's' : ''} for “{query}”
            </p>
          )}

          {loading ? (
            loadingRows(AUTHOR_GRID, compact ? 4 : 6)
          ) : searchError ? null : allAuthorResults.length === 0 ? (
            <div className="rounded-lg border border-border bg-bg-secondary py-16 text-center">
              <User size={36} className="mx-auto mb-3 text-text-tertiary opacity-40" />
              <p className="text-sm font-medium text-text-secondary">No authors found</p>
              <p className="text-xs text-text-tertiary mt-1">Try a different name.</p>
            </div>
          ) : (
            <Table.Root>
              <Table.Header template={AUTHOR_GRID}>
                <Table.HeaderCell />
                <Table.HeaderCell>Author</Table.HeaderCell>
                <Table.HeaderCell>Works</Table.HeaderCell>
                <Table.HeaderCell align="right">Action</Table.HeaderCell>
              </Table.Header>
              {allAuthorResults.map((a) => {
                const added = addedKeys.has(a.olid);
                return (
                  <Table.Row key={a.olid} template={AUTHOR_GRID}>
                    <Table.Cell>
                      <Cover src={a.cover_url ?? undefined} alt={a.name} kind="author" />
                    </Table.Cell>
                    <Table.Cell>
                      <div className="flex items-center gap-2 min-w-0">
                        <KindTag kind="authors" />
                        <span
                          className="text-card-title font-medium text-text-primary truncate"
                          title={a.name}
                        >
                          {a.name}
                        </span>
                      </div>
                    </Table.Cell>
                    <Table.Cell>
                      <span className="text-sm text-text-secondary truncate block">
                        <span className="tabular-nums">{a.work_count}</span> work
                        {a.work_count !== 1 ? 's' : ''}
                        {a.top_work && (
                          <span className="text-text-tertiary"> · {a.top_work}</span>
                        )}
                      </span>
                    </Table.Cell>
                    <Table.Cell align="right">
                      {added ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-accent-green">
                          <CheckCircle2 size={15} />
                          Monitored
                        </span>
                      ) : (
                        <Button
                          variant="primary"
                          size="sm"
                          icon={<Plus size={13} />}
                          disabled={adding}
                          loading={adding}
                          onClick={() => handleAddAuthor(a)}
                        >
                          Monitor
                        </Button>
                      )}
                    </Table.Cell>
                  </Table.Row>
                );
              })}
            </Table.Root>
          )}
        </div>
      )}

      {/* Book / audiobook results */}
      {type !== 'authors' && searched && (
        <div className="flex flex-col gap-3">
          {!loading && !searchError && (
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm text-text-tertiary tabular-nums">
                {allResults.length} result{allResults.length !== 1 ? 's' : ''} for “{query}”
                {totalPages > 1 && ` · Page ${page} of ${totalPages}`}
              </p>
              {pagination}
            </div>
          )}

          {loading ? (
            loadingRows(RESULT_GRID, compact ? 4 : 6)
          ) : searchError ? null : allResults.length === 0 ? (
            <div className="rounded-lg border border-border bg-bg-secondary py-16 text-center">
              {type === 'audiobooks' ? (
                <Headphones size={36} className="mx-auto mb-3 text-text-tertiary opacity-40" />
              ) : (
                <BookOpen size={36} className="mx-auto mb-3 text-text-tertiary opacity-40" />
              )}
              <p className="text-sm font-medium text-text-secondary">No results found</p>
              <p className="text-xs text-text-tertiary mt-1">Try a different query.</p>
            </div>
          ) : (
            <>
              <Table.Root>
                <Table.Header template={RESULT_GRID}>
                  <Table.HeaderCell />
                  <Table.HeaderCell>Title</Table.HeaderCell>
                  <Table.HeaderCell>Details</Table.HeaderCell>
                  <Table.HeaderCell align="right">Action</Table.HeaderCell>
                </Table.Header>
                {results.map((r) => {
                  const added = addedKeys.has(r.key);
                  const cover = r.cover_url ?? coverUrl(r.cover_i);
                  const author = r.author_name?.[0] ?? 'Unknown Author';
                  const meta = [
                    r.first_publish_year,
                    r.publisher?.[0],
                    r.number_of_pages_median && `${r.number_of_pages_median}p`,
                  ]
                    .filter(Boolean)
                    .join(' · ');
                  return (
                    <Table.Row key={r.key} template={RESULT_GRID}>
                      <Table.Cell>
                        <Cover src={cover} alt={r.title} kind={coverKind} />
                      </Table.Cell>
                      <Table.Cell>
                        <div className="flex items-center gap-2 min-w-0">
                          <KindTag kind={type} />
                          <span
                            className="text-card-title font-medium text-text-primary truncate"
                            title={r.title}
                          >
                            {r.title}
                          </span>
                        </div>
                        <p className="text-xs text-text-tertiary truncate mt-0.5">{author}</p>
                      </Table.Cell>
                      <Table.Cell>
                        <span className="text-sm text-text-secondary tabular-nums truncate block">
                          {meta || '—'}
                        </span>
                        {r.isbn?.[0] && (
                          <span className="text-micro text-text-tertiary font-mono truncate block mt-0.5">
                            ISBN {r.isbn[0]}
                          </span>
                        )}
                      </Table.Cell>
                      <Table.Cell align="right">
                        {added ? (
                          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-accent-green">
                            <CheckCircle2 size={15} />
                            Added
                          </span>
                        ) : (
                          <Button
                            variant="primary"
                            size="sm"
                            icon={<Plus size={13} />}
                            disabled={adding}
                            loading={adding}
                            onClick={() => handleAdd(r)}
                          >
                            Add
                          </Button>
                        )}
                      </Table.Cell>
                    </Table.Row>
                  );
                })}
              </Table.Root>

              {totalPages > 1 && (
                <div className="flex items-center justify-center pt-2">
                  {pagination}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
};

export default AddPanel;
