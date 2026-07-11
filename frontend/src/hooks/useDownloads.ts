import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

export interface Download {
  id: number;
  book_id?: number;
  title: string;
  author: string;  // not in API — kept for UI compat, always ''
  type: 'book' | 'audiobook';
  status: 'queued' | 'downloading' | 'completed' | 'failed' | 'importing' | 'imported' | 'removed';
  progress?: number;
  // Normalised display fields (derived from backend raw fields below)
  size?: string;   // human-readable, from size_bytes
  speed?: string;  // human-readable, from download_speed
  eta?: string;    // human-readable, from eta_seconds
  // Raw backend fields
  size_bytes?: number | null;
  download_speed?: number | null;
  eta_seconds?: number | null;
  nzb_url?: string;
  downloader_id?: string;
  sab_send_attempts?: number;
  created_at?: string;
  updated_at?: string;
  // Optional — absent on older payloads and on usenet rows.
  protocol?: 'usenet' | 'torrent';
  seeders?: number | null;
  ratio?: number | null;
}

export interface NzbSearchResult {
  id?: string;
  title: string;
  indexer: string;
  size?: number;      // bytes from backend
  size_mb?: number;   // optional pre-computed MB (not from backend, kept for compat)
  grabs?: number;
  pub_date?: string;
  nzb_url: string;
  guid: string;
  category?: string;
  score?: number;
  // Optional — absent on older payloads and on usenet results.
  protocol?: 'usenet' | 'torrent';
  seeders?: number | null;
}

export interface GrabPayload {
  nzb_url: string;
  title: string;
  category?: string;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes === 0) return '—';
  const gb = bytes / (1024 * 1024 * 1024);
  if (gb >= 1) return `${gb.toFixed(2)} GB`;
  const mb = bytes / (1024 * 1024);
  if (mb >= 1) return `${mb.toFixed(1)} MB`;
  const kb = bytes / 1024;
  return `${kb.toFixed(0)} KB`;
}

function formatSpeed(bytesPerSec: number): string {
  const mb = bytesPerSec / (1024 * 1024);
  if (mb >= 1) return `${mb.toFixed(1)} MB/s`;
  const kb = bytesPerSec / 1024;
  return `${kb.toFixed(0)} KB/s`;
}

function formatEta(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return `${h}h ${m}m`;
}

function normalizeDownload(raw: Record<string, unknown>): Download {
  return {
    ...raw,
    id: raw.id as number,
    title: raw.title as string,
    author: '',
    type: raw.type as Download['type'],
    status: raw.status as Download['status'],
    size: raw.size_bytes != null ? formatBytes(raw.size_bytes as number) : undefined,
    speed: raw.download_speed != null ? formatSpeed(raw.download_speed as number) : undefined,
    eta: raw.eta_seconds != null ? formatEta(raw.eta_seconds as number) : undefined,
  };
}

export function useDownloads() {
  return useQuery<Download[]>({
    queryKey: ['downloads'],
    queryFn: async () => {
      const [active, history] = await Promise.all([
        api.get('/downloads/active').then((r) => {
          const d = r.data;
          if (Array.isArray(d)) return d.map(normalizeDownload);
          return [];
        }).catch(() => []),
        api.get('/downloads/history').then((r) => {
          const d = r.data;
          if (Array.isArray(d)) return d.map(normalizeDownload);
          if (d?.items) return (d.items as Record<string, unknown>[]).map(normalizeDownload);
          return [];
        }).catch(() => []),
      ]);
      return [...active, ...history];
    },
    retry: false,
    staleTime: 10_000,
    refetchInterval: 15_000, // poll every 15s for live status
  });
}

export function useSearchNzb() {
  return useMutation<NzbSearchResult[], Error, { query: string; category?: string }>({
    mutationFn: ({ query, category }) => {
      if (category === 'audiobooks') {
        // NZB search for audiobooks via dedicated endpoint
        return api
          .get('/search/audiobooks/nzb', { params: { q: query } })
          .then((r) => {
            const d = r.data;
            if (Array.isArray(d)) return d;
            if (d?.items) return d.items;
            if (d?.results) return d.results;
            return [];
          });
      }
      // Books NZB search: there is no standalone /search/books/nzb endpoint.
      // Return empty — users should search from the Book Detail modal instead.
      return Promise.resolve([]);
    },
  });
}

export function useGrab() {
  const queryClient = useQueryClient();
  return useMutation<Download, Error, GrabPayload>({
    mutationFn: (payload) =>
      api.post('/downloads/grab', payload).then((r) => {
        const raw = r.data?.data ?? r.data;
        return normalizeDownload(raw);
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['downloads'] });
    },
  });
}
