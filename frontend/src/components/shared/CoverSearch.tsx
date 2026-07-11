import React, { useState, useCallback, useEffect } from 'react';
// useCallback used by handleSelectCover below
import { Camera, Check, X, Loader2, Search, AlertCircle, Image } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { clsx } from 'clsx';
import { Input } from './Input';
import { Button } from './Button';
import api from '../../api/client';
import { errorDetail } from '../../utils/errorMessage';

interface CoverResult {
  url: string;
  source: 'openlibrary' | 'googlebooks';
  title?: string;
}

interface CoverSearchPanelProps {
  bookId: string | number;
  title: string;
  author: string;
  type: 'book' | 'audiobook';
  onClose: () => void;
  onCoverChanged?: (newUrl: string) => void;
}

async function fetchOpenLibraryCovers(query: string): Promise<CoverResult[]> {
  const url = `https://openlibrary.org/search.json?q=${encodeURIComponent(query)}&limit=12&fields=cover_i,title,author_name`;
  const res = await fetch(url);
  if (!res.ok) return [];
  const data = await res.json();
  const results: CoverResult[] = [];
  for (const doc of data.docs ?? []) {
    if (doc.cover_i) {
      results.push({
        url: `https://covers.openlibrary.org/b/id/${doc.cover_i}-L.jpg`,
        source: 'openlibrary',
        title: doc.title,
      });
    }
  }
  return results;
}


export const CoverSearchPanel: React.FC<CoverSearchPanelProps> = ({
  bookId,
  title,
  author,
  type,
  onClose,
  onCoverChanged,
}) => {
  const queryClient = useQueryClient();
  const audio = type === 'audiobook';
  const apiPath = audio ? `/audiobooks/${bookId}` : `/books/${bookId}`;

  const [query, setQuery] = useState(`${title} ${author}`);
  const [results, setResults] = useState<CoverResult[]>([]);
  const [searchState, setSearchState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [searchError, setSearchError] = useState('');
  const [selectedUrl, setSelectedUrl] = useState<string | null>(null);
  const [patchState, setPatchState] = useState<'idle' | 'loading' | 'success' | 'error'>('idle');
  const [patchError, setPatchError] = useState('');

  const doSearch = useCallback(async (q: string) => {
    if (!q.trim()) return;
    setSearchState('loading');
    setSearchError('');
    setResults([]);
    setSelectedUrl(null);
    setPatchState('idle');
    try {
      const olCovers = await fetchOpenLibraryCovers(q);
      setResults(olCovers);
      setSearchState('idle');
    } catch (err) {
      console.error('Cover search failed:', err);
      setSearchError('Failed to fetch covers. Try again.');
      setSearchState('error');
    }
  }, []);

  // Auto-search on mount
  useEffect(() => {
    const initialQuery = `${title} ${author}`.trim();
    if (initialQuery) {
      window.setTimeout(() => void doSearch(initialQuery), 0);
    }
  }, [author, doSearch, title]);

  const handleSelectCover = useCallback(async (coverUrl: string) => {
    setSelectedUrl(coverUrl);
    setPatchState('loading');
    setPatchError('');
    try {
      await api.patch(apiPath, { cover_url: coverUrl });
      queryClient.invalidateQueries({ queryKey: audio ? ['audiobooks'] : ['books'] });
      setPatchState('success');
      onCoverChanged?.(coverUrl);
    } catch (err: unknown) {
      setPatchState('error');
      setPatchError(errorDetail(err, 'Failed to update cover'));
      setSelectedUrl(null);
    }
  }, [apiPath, audio, queryClient, onCoverChanged]);

  return (
    <div className="rounded-md border border-border bg-bg-tertiary overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 flex items-center justify-between border-b border-border">
        <div className="flex items-center gap-2">
          <Image size={14} className={audio ? 'text-audio' : 'text-accent'} />
          <h3 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">
            Change Cover Art
          </h3>
        </div>
        <button
          onClick={onClose}
          title="Cancel"
          aria-label="Cancel"
          className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
        >
          <X size={14} />
        </button>
      </div>

      {/* Search bar */}
      <div className="px-4 py-3 flex items-end gap-2">
        <Input
          className="flex-1"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && doSearch(query)}
          placeholder="Search for cover art…"
        />
        <Button
          variant={audio ? 'audio' : 'book'}
          size="lg"
          icon={<Search size={14} />}
          loading={searchState === 'loading'}
          disabled={!query.trim()}
          onClick={() => doSearch(query)}
        >
          Search
        </Button>
      </div>

      {/* Error */}
      {searchState === 'error' && (
        <div className="mx-4 mb-3 flex items-center gap-2 rounded-md bg-accent-red/10 border border-accent-red/30 px-3 py-2 text-xs text-accent-red">
          <AlertCircle size={13} className="flex-shrink-0" />
          {searchError}
        </div>
      )}

      {/* Patch error */}
      {patchState === 'error' && (
        <div className="mx-4 mb-3 flex items-center gap-2 rounded-md bg-accent-red/10 border border-accent-red/30 px-3 py-2 text-xs text-accent-red">
          <AlertCircle size={13} className="flex-shrink-0" />
          {patchError}
        </div>
      )}

      {/* Success message */}
      {patchState === 'success' && (
        <div className="mx-4 mb-3 flex items-center gap-2 rounded-md bg-accent-green/10 border border-accent-green/30 px-3 py-2 text-xs text-accent-green">
          <Check size={13} className="flex-shrink-0" />
          Cover updated. Close the panel when you're done.
        </div>
      )}

      {/* Results grid */}
      {results.length > 0 && (
        <div className="px-4 pb-4">
          <p className="text-xs text-text-tertiary mb-2">
            {results.length} covers found — click to apply
          </p>
          <div
            className="grid gap-2 overflow-y-auto"
            style={{
              gridTemplateColumns: 'repeat(auto-fill, minmax(72px, 1fr))',
              maxHeight: '240px',
            }}
          >
            {results.map((cover, i) => {
              const isSelected = selectedUrl === cover.url;
              return (
                <button
                  key={`${cover.source}-${i}`}
                  onClick={() => handleSelectCover(cover.url)}
                  disabled={patchState === 'loading'}
                  title={cover.title ?? cover.source}
                  className={clsx(
                    'group relative rounded-md overflow-hidden border transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60',
                    isSelected ? 'border-accent' : 'border-border hover:border-border-strong',
                  )}
                  style={{ aspectRatio: '2/3' }}
                >
                  <img
                    src={cover.url}
                    alt={cover.title ?? 'Cover'}
                    className="w-full h-full object-cover"
                    loading="lazy"
                    onError={(e) => {
                      // Hide broken images
                      (e.target as HTMLImageElement).parentElement!.style.display = 'none';
                    }}
                  />
                  {/* Hover overlay */}
                  <div className="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity duration-150 flex items-center justify-center">
                    {patchState === 'loading' && isSelected ? (
                      <Loader2 size={20} className="animate-spin text-white" />
                    ) : (
                      <Camera size={18} className="text-white" />
                    )}
                  </div>
                  {/* Selected checkmark */}
                  {isSelected && patchState !== 'loading' && (
                    <div className="absolute inset-0 flex items-center justify-center bg-accent/30">
                      <div className="rounded-md bg-accent p-1">
                        <Check size={16} className="text-white" />
                      </div>
                    </div>
                  )}
                  {/* Source badge */}
                  <span className="absolute bottom-0 left-0 right-0 px-1 py-0.5 text-center text-micro text-white/70 bg-black/60">
                    {cover.source === 'openlibrary' ? 'OL' : 'GB'}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Empty state after search */}
      {searchState === 'idle' && results.length === 0 && (
        <div className="px-4 pb-4 text-center text-sm text-text-tertiary">
          Search for a title above to find cover art.
        </div>
      )}
    </div>
  );
};

/** Small trigger button — neutral ghost camera over the cover (no glass/blur). */
export const ChangeCoverButton: React.FC<{
  onClick: () => void;
  accentColor?: string;
}> = ({ onClick }) => (
  <button
    onClick={onClick}
    title="Change cover art"
    aria-label="Change cover art"
    className="absolute bottom-1.5 right-1.5 p-1.5 rounded-md bg-bg-primary/80 border border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
  >
    <Camera size={13} />
  </button>
);
