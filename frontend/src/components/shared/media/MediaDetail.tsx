import React, { useState } from 'react';
import {
  BookOpen,
  Download,
  Heart,
  Search,
  Trash2,
  Calendar,
  Hash,
  Clock,
  Mic,
  Loader2,
  CheckCircle,
  AlertCircle,
  Camera,
} from 'lucide-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { clsx } from 'clsx';
import { Modal } from '../Modal';
import { StatusBadge } from '../StatusBadge';
import { Button } from '../Button';
import { Cover } from '../Cover';
import { CoverSearchPanel, ChangeCoverButton } from '../CoverSearch';
import { ProfileSelect } from '../ProfileSelect';
import { ProtocolBadge } from '../ProtocolBadge';
import api from '../../../api/client';
import { errorDetail } from '../../../utils/errorMessage';
import { MEDIA, type MediaItem, type MediaKind } from './media';
import type { Book, AudioBook } from '../../../hooks/useBooks';

interface NzbResult {
  title: string;
  guid: string;
  link: string;
  nzb_url: string;
  size: number;
  indexer: string;
  pub_date: string;
  files: number;
  grabs: number;
  // Optional — absent on older payloads and on usenet results.
  protocol?: 'usenet' | 'torrent';
  seeders?: number | null;
}

interface SearchResults {
  book_id: number;
  book_title: string;
  author: string;
  results: NzbResult[];
}

interface MediaDetailProps {
  item: MediaItem | null;
  media: MediaKind;
  isOpen: boolean;
  onClose: () => void;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes === 0) return '—';
  const gb = bytes / (1024 * 1024 * 1024);
  if (gb >= 1) return `${gb.toFixed(2)} GB`;
  const mb = bytes / (1024 * 1024);
  return `${mb.toFixed(1)} MB`;
}

function formatDate(dateStr: string): string {
  if (!dateStr) return '—';
  try {
    return new Date(dateStr).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
  } catch {
    return dateStr;
  }
}

/** Section panel — calm inset card, hairline border, rounded-md (no rounded-xl). */
const Panel: React.FC<{ children: React.ReactNode; className?: string }> = ({ children, className }) => (
  <div className={clsx('rounded-md border border-border bg-bg-tertiary', className)}>{children}</div>
);

/** Micro uppercase section label, consistent across the detail panel. */
const SectionLabel: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <h3 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">{children}</h3>
);

const GrabButton: React.FC<{ result: NzbResult; itemId: string | number; media: MediaKind }> = ({
  result,
  itemId,
  media,
}) => {
  const [state, setState] = useState<'idle' | 'loading' | 'success' | 'error'>('idle');
  const [errorMsg, setErrorMsg] = useState('');
  const cfg = MEDIA[media];

  const clientName = result.protocol === 'torrent' ? 'torrent client' : 'SABnzbd';

  const handleGrab = async () => {
    setState('loading');
    setErrorMsg('');
    try {
      await api.post(`/${cfg.noun}/${itemId}/grab`, {
        nzb_url: result.nzb_url,
        title: result.title,
        protocol: result.protocol ?? 'usenet',
      });
      setState('success');
    } catch (err: unknown) {
      setState('error');
      setErrorMsg(errorDetail(err, `Failed to send to ${clientName}`));
    }
  };

  if (state === 'success') {
    return (
      <div className="flex items-center gap-1.5 text-xs font-medium text-accent-green whitespace-nowrap">
        <CheckCircle size={13} />
        Sent to {clientName}
      </div>
    );
  }

  if (state === 'error') {
    return (
      <div className="flex flex-col items-end gap-1">
        <Button variant="destructive" size="sm" onClick={handleGrab}>
          Retry
        </Button>
        <span className="text-micro text-accent-red max-w-[120px] text-right truncate" title={errorMsg}>
          {errorMsg}
        </span>
      </div>
    );
  }

  return (
    <Button
      variant={cfg.variant}
      size="sm"
      icon={<Download size={12} />}
      loading={state === 'loading'}
      onClick={handleGrab}
    >
      Grab
    </Button>
  );
};

/**
 * Item detail modal, parameterized over book | audio. Replaces BookDetail +
 * AudioDetail. Preserves: indexer search + per-result Grab, cover search,
 * mark/add-wanted, remove, and the audio-only "missing → Retry Download".
 *
 * Functional theme: small Cover thumbnail, calm rounded-md panels with hairline
 * borders, micro uppercase section labels, and the shared Button primitive for
 * every action (no saturated fills / scale-pop).
 */
export const MediaDetail: React.FC<MediaDetailProps> = ({ item, media, isOpen, onClose }) => {
  const cfg = MEDIA[media];
  const queryClient = useQueryClient();
  const [searchResults, setSearchResults] = useState<SearchResults | null>(null);
  const [searchState, setSearchState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [searchError, setSearchError] = useState('');
  const [showCoverSearch, setShowCoverSearch] = useState(false);
  const [coverUrl, setCoverUrl] = useState<string | undefined>(undefined);
  // Local mirror of the assigned profile so the picker reflects the choice
  // immediately (the list query invalidates, but the open modal keeps the
  // stale `item` prop until the parent re-renders with fresh data).
  const itemProfileId = (item as (MediaItem & { quality_profile_id?: number | null }) | null)
    ?.quality_profile_id ?? null;
  const [profileOverride, setProfileOverride] = useState<{
    itemId: number;
    value: number | null;
  } | null>(null);
  const profileId = profileOverride && profileOverride.itemId === item?.id
    ? profileOverride.value
    : itemProfileId;

  const removeMutation = useMutation({
    mutationFn: () => api.delete(`/${cfg.noun}/${item!.id}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [cfg.queryKey] });
      onClose();
    },
  });

  const markWantedMutation = useMutation({
    mutationFn: () => api.patch(`/${cfg.noun}/${item!.id}`, { status: 'wanted' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [cfg.queryKey] });
    },
  });

  // Assign a quality profile to this item (null => fall back to the default).
  const profileMutation = useMutation({
    mutationFn: (profileId: number | null) =>
      api.patch(`/${cfg.noun}/${item!.id}`, { quality_profile_id: profileId }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [cfg.queryKey] });
    },
  });

  const handleSearch = async () => {
    if (!item) return;
    setSearchState('loading');
    setSearchError('');
    setSearchResults(null);
    try {
      const res = await api.get<SearchResults>(`/${cfg.noun}/${item.id}/search-downloads`);
      setSearchResults(res.data);
      setSearchState('idle');
    } catch (err: unknown) {
      setSearchError(errorDetail(err, 'Search failed'));
      setSearchState('error');
    }
  };

  if (!item) return null;

  const audio = media === 'audio';
  const asAudio = audio ? (item as AudioBook) : null;
  const asBook = !audio ? (item as Book) : null;
  const displayCover = coverUrl ?? item.cover_url;

  return (
    <Modal isOpen={isOpen} onClose={onClose} width="max-w-2xl">
      <div className="flex flex-col gap-5">
        {/* Cover + metadata */}
        <div className="flex gap-4">
          <div className="relative flex-shrink-0 group">
            <div className={audio ? 'w-28' : 'w-24'}>
              <Cover src={displayCover} alt={item.title} kind={audio ? 'audio' : 'book'} size="grid" />
            </div>
            <div className="opacity-0 group-hover:opacity-100 transition-opacity duration-150">
              <ChangeCoverButton onClick={() => setShowCoverSearch((v) => !v)} />
            </div>
          </div>

          <div className="flex-1 flex flex-col gap-3 min-w-0">
            <div>
              <h2 className="text-page-title font-semibold text-text-primary leading-tight">{item.title}</h2>
              <p className="text-sm text-text-secondary mt-1">{item.author}</p>
            </div>

            <StatusBadge status={item.status} />

            <div className="flex flex-col gap-1.5 text-xs text-text-tertiary">
              {/* Audio-specific */}
              {asAudio?.narrator && (
                <div className="flex items-center gap-1.5 text-audio">
                  <Mic size={12} />
                  <span className="font-medium">{asAudio.narrator}</span>
                </div>
              )}
              {asAudio?.duration && (
                <div className="flex items-center gap-1.5">
                  <Clock size={12} />
                  <span className="tabular-nums">{asAudio.duration}</span>
                </div>
              )}
              {item.year && (
                <div className="flex items-center gap-1.5">
                  <Calendar size={12} />
                  <span className="tabular-nums">{item.year}</span>
                </div>
              )}
              {/* Book-specific */}
              {asBook?.isbn && (
                <div className="flex items-center gap-1.5">
                  <Hash size={12} />
                  <span className="font-mono">{asBook.isbn}</span>
                </div>
              )}
              {asBook?.pages && (
                <div className="flex items-center gap-1.5">
                  <BookOpen size={12} />
                  <span className="tabular-nums">{asBook.pages.toLocaleString()} pages</span>
                </div>
              )}
              {item.publisher && (
                <div className="flex items-center gap-1.5">
                  <span className="opacity-70">Published by</span>
                  <span>{item.publisher}</span>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Description */}
        {item.description && (
          <Panel className="p-4">
            <SectionLabel>Description</SectionLabel>
            <p className="text-sm text-text-secondary leading-relaxed mt-2">{item.description}</p>
          </Panel>
        )}

        {/* Quality profile assignment */}
        <Panel className="p-4 flex items-center justify-between gap-4">
          <div className="flex flex-col gap-0.5 min-w-0">
            <SectionLabel>Quality Profile</SectionLabel>
            <p className="text-xs text-text-tertiary leading-relaxed">
              Controls which formats are grabbed for this {cfg.nounSingular} and when upgrades stop.
            </p>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {profileMutation.isPending && (
              <Loader2 size={14} className="animate-spin text-text-tertiary" />
            )}
            {profileMutation.isSuccess && !profileMutation.isPending && (
              <CheckCircle size={14} className="text-accent-green" />
            )}
            <ProfileSelect
              className="w-52"
              mediaKind={media}
              value={profileId}
              disabled={profileMutation.isPending}
              onChange={(id) => {
                setProfileOverride({ itemId: item.id, value: id });
                profileMutation.mutate(id);
              }}
            />
          </div>
        </Panel>

        {/* Actions */}
        <div className="flex flex-wrap gap-2">
          <Button
            variant={cfg.variant}
            icon={searchState === 'loading' ? <Loader2 size={15} className="animate-spin" /> : <Search size={15} />}
            onClick={handleSearch}
            disabled={searchState === 'loading'}
          >
            Search Indexers
          </Button>
          <Button variant="secondary" icon={<Camera size={15} />} onClick={() => setShowCoverSearch((v) => !v)}>
            {showCoverSearch ? 'Hide Cover Search' : 'Change Cover'}
          </Button>
          {item.status === 'wanted' && (
            <Button
              variant={cfg.variant}
              icon={searchState === 'loading' ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />}
              onClick={handleSearch}
              disabled={searchState === 'loading'}
            >
              Download
            </Button>
          )}
          {item.status !== 'wanted' && (
            <Button
              variant="secondary"
              icon={markWantedMutation.isPending ? <Loader2 size={15} className="animate-spin" /> : <Heart size={15} />}
              onClick={() => markWantedMutation.mutate()}
              disabled={markWantedMutation.isPending}
            >
              {audio ? 'Add to Wanted' : 'Mark Wanted'}
            </Button>
          )}
          {audio && item.status === 'missing' && (
            <Button
              variant={cfg.variant}
              icon={searchState === 'loading' ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />}
              onClick={handleSearch}
              disabled={searchState === 'loading'}
            >
              Retry Download
            </Button>
          )}
          <Button
            variant="destructive"
            icon={removeMutation.isPending ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />}
            onClick={() => removeMutation.mutate()}
            disabled={removeMutation.isPending}
          >
            Remove
          </Button>
        </div>

        {/* Cover search panel */}
        {showCoverSearch && (
          <CoverSearchPanel
            bookId={item.id}
            title={item.title}
            author={item.author}
            type={audio ? 'audiobook' : 'book'}
            onClose={() => setShowCoverSearch(false)}
            onCoverChanged={(url) => setCoverUrl(url)}
          />
        )}

        {/* Search error */}
        {searchState === 'error' && (
          <div className="flex items-center gap-2 rounded-md bg-accent-red/10 border border-accent-red/30 px-4 py-3 text-sm text-accent-red">
            <AlertCircle size={15} className="flex-shrink-0" />
            {searchError}
          </div>
        )}

        {/* Remove error */}
        {removeMutation.isError && (
          <div className="flex items-center gap-2 rounded-md bg-accent-red/10 border border-accent-red/30 px-4 py-3 text-sm text-accent-red">
            <AlertCircle size={15} className="flex-shrink-0" />
            Failed to remove {cfg.nounSingular}. Try again.
          </div>
        )}

        {/* NZB Results */}
        {searchResults && (
          <Panel className="overflow-hidden">
            <div className="px-4 py-3 border-b border-border flex items-center justify-between">
              <SectionLabel>Indexer Results</SectionLabel>
              <span className="text-xs text-text-tertiary tabular-nums">{searchResults.results.length} found</span>
            </div>

            {searchResults.results.length === 0 ? (
              <div className="px-4 py-6 text-center text-sm text-text-tertiary">
                No results found for this title.
              </div>
            ) : (
              <div className="overflow-y-auto max-h-[300px] divide-y divide-border">
                {searchResults.results.map((result) => (
                  <div key={result.guid} className="px-4 py-3 flex items-start gap-3 hover:bg-white/[0.02] transition-colors duration-150">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 min-w-0">
                        <ProtocolBadge protocol={result.protocol} />
                        <p className="text-sm font-medium text-text-primary truncate" title={result.title}>
                          {result.title}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-1 text-xs text-text-tertiary tabular-nums">
                        <span className="font-medium text-text-secondary">{result.indexer}</span>
                        <span>{formatBytes(result.size)}</span>
                        {result.protocol === 'torrent' && result.seeders != null ? (
                          <span>{result.seeders} seeders</span>
                        ) : (
                          <span>{result.grabs} grabs</span>
                        )}
                        <span>{formatDate(result.pub_date)}</span>
                      </div>
                    </div>
                    <GrabButton result={result} itemId={item.id} media={media} />
                  </div>
                ))}
              </div>
            )}
          </Panel>
        )}

        {/* File path */}
        {item.file_path && (
          <Panel className="px-3 py-2">
            <p className="text-xs text-text-tertiary font-mono break-all">{item.file_path}</p>
          </Panel>
        )}
      </div>
    </Modal>
  );
};

export default MediaDetail;
