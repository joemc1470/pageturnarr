import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../../api/client';
import type { Download } from '../../hooks/useDownloads';

/**
 * Backend `DownloadResponse` carries a couple of fields the shared `Download`
 * interface doesn't declare yet (`indexer`, `completed_at`, `started_at`). We
 * can't widen that shared type from here (it's owned elsewhere), so the Activity
 * tables read against this local augmentation — every field below is real and
 * returned by /downloads/active and /downloads/history.
 */
export interface ActivityDownload extends Download {
  indexer?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
}

/**
 * Activity-scoped data layer.
 *
 * The shared `useDownloads` hook merges /active + /history into one flat list
 * (handy for the ActivityStrip), but the Activity page needs them split into a
 * real Queue tab and a History tab. Rather than re-shape the shared hook (other
 * call sites depend on it), Activity reads the two endpoints independently here.
 *
 * No normalisation magic — components format the raw backend fields
 * (size_bytes / download_speed / eta_seconds / progress) via downloadFormat.
 */

const ACTIVE_KEY = ['downloads', 'active'] as const;
const HISTORY_KEY = ['downloads', 'history'] as const;

interface HistoryResponse {
  items: ActivityDownload[];
  total: number;
  page: number;
  per_page: number;
  pages: number;
}

/** Live queue: queued + downloading + importing. Polls for real-time progress. */
export function useActiveDownloads() {
  return useQuery<ActivityDownload[]>({
    queryKey: ACTIVE_KEY,
    queryFn: async () => {
      const r = await api.get('/downloads/active');
      return Array.isArray(r.data) ? (r.data as ActivityDownload[]) : [];
    },
    retry: false,
    staleTime: 5_000,
    refetchInterval: 5_000, // queue is the live view — poll briskly
  });
}

/** Terminal history: completed / imported / failed / removed, newest first. */
export function useDownloadHistory(perPage = 100) {
  return useQuery<HistoryResponse>({
    queryKey: HISTORY_KEY,
    queryFn: async () => {
      const r = await api.get('/downloads/history', { params: { per_page: perPage } });
      const d = r.data;
      if (Array.isArray(d)) {
        return { items: d as ActivityDownload[], total: d.length, page: 1, per_page: perPage, pages: 1 };
      }
      return {
        items: Array.isArray(d?.items) ? (d.items as ActivityDownload[]) : [],
        total: d?.total ?? 0,
        page: d?.page ?? 1,
        per_page: d?.per_page ?? perPage,
        pages: d?.pages ?? 0,
      };
    },
    retry: false,
    staleTime: 15_000,
    refetchInterval: 30_000,
  });
}

/**
 * Remove a download. Backend marks it `removed` (DELETE /downloads/{id}, 204)
 * and it drops out of /active into history on the next refetch.
 */
export function useRemoveDownload() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: async (id) => {
      await api.delete(`/downloads/${id}`);
    },
    onSuccess: () => {
      // Prefix-invalidate: covers ['downloads'], ['downloads','active'],
      // ['downloads','history'] and the shared ActivityStrip query.
      qc.invalidateQueries({ queryKey: ['downloads'] });
    },
  });
}

/**
 * Blocklist a release so the scoring gate never re-grabs it. The backend keys
 * on release_title (guid optional), and DownloadResponse.title IS that title.
 */
export function useBlocklistDownload() {
  const qc = useQueryClient();
  return useMutation<void, Error, { id: number; title: string }>({
    mutationFn: async ({ id, title }) => {
      await api.post('/blocklist', {
        release_title: title,
        reason: 'Blocklisted from Activity queue',
      });
      // Also remove it from the active queue so it stops trying.
      await api.delete(`/downloads/${id}`).catch(() => {});
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['downloads'] });
      qc.invalidateQueries({ queryKey: ['blocklist'] });
    },
  });
}
