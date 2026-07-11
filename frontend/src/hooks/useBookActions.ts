import { useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Per-book action hooks: delete, toggle-monitor, grab-best.
 * Lives next to useBooks (queries) for symmetry with useAddToLibrary
 * which colocates author/book search + add mutations.
 */

export function useDeleteBook() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (bookId) => api.delete(`/books/${bookId}`).then(() => undefined),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['books'] });
    },
  });
}

export function useToggleMonitorBook() {
  const queryClient = useQueryClient();
  return useMutation<{ id: number }, Error, { bookId: number; monitored: boolean }>({
    mutationFn: ({ bookId, monitored }) =>
      api.patch(`/books/${bookId}`, { monitored }).then((r) => r.data?.data ?? r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['books'] });
    },
  });
}

/**
 * Search indexers for a book and grab the top scored result in one call.
 * The backend's `search_missing` scheduler does this same composition
 * automatically every 6h (when auto_download_wanted is on); this is the
 * manual per-card version exposed in the Monitored grid.
 */
export function useSearchAndGrabBook() {
  const queryClient = useQueryClient();
  return useMutation<
    { grabbed: boolean; title?: string; reason?: string },
    Error,
    number
  >({
    mutationFn: async (bookId) => {
      // 1. Search indexers — backend already returns scored + sorted results
      const searchRes = await api.get(`/books/${bookId}/search-downloads`);
      const results: Record<string, unknown>[] =
        searchRes.data?.results ??
        searchRes.data?.items ??
        (Array.isArray(searchRes.data) ? searchRes.data : []);
      if (results.length === 0) {
        return { grabbed: false, reason: 'no_results' };
      }
      const top = results[0];
      const nzbUrl = top.nzb_url ?? top.link ?? top.url;
      if (!nzbUrl) {
        return { grabbed: false, reason: 'no_nzb_url' };
      }
      // 2. Grab — POST to /books/{id}/grab (NOT generic /downloads/grab,
      // because the per-book endpoint links the Download row to the Book
      // for post-import author/path resolution).
      await api.post(`/books/${bookId}/grab`, {
        nzb_url: nzbUrl,
        protocol: (top.protocol as string) ?? 'usenet',
        title: top.title as string,
        guid: top.guid as string,
        category: 'books',
      });
      return { grabbed: true, title: top.title as string };
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['books'] });
      queryClient.invalidateQueries({ queryKey: ['downloads'] });
    },
  });
}

// ── Audiobook parallels ────────────────────────────────────────────

export function useDeleteAudiobook() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => api.delete(`/audiobooks/${id}`).then(() => undefined),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
    },
  });
}

export function useToggleMonitorAudiobook() {
  const queryClient = useQueryClient();
  return useMutation<{ id: number }, Error, { id: number; monitored: boolean }>({
    mutationFn: ({ id, monitored }) =>
      api.patch(`/audiobooks/${id}`, { monitored }).then((r) => r.data?.data ?? r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
    },
  });
}

export function useSearchAndGrabAudiobook() {
  const queryClient = useQueryClient();
  return useMutation<
    { grabbed: boolean; title?: string; reason?: string },
    Error,
    number
  >({
    mutationFn: async (id) => {
      const searchRes = await api.get(`/audiobooks/${id}/search-downloads`);
      const results: Record<string, unknown>[] =
        searchRes.data?.results ??
        searchRes.data?.items ??
        (Array.isArray(searchRes.data) ? searchRes.data : []);
      if (results.length === 0) return { grabbed: false, reason: 'no_results' };
      const top = results[0];
      const nzbUrl = top.nzb_url ?? top.link ?? top.url;
      if (!nzbUrl) return { grabbed: false, reason: 'no_nzb_url' };
      await api.post(`/audiobooks/${id}/grab`, {
        nzb_url: nzbUrl,
        title: top.title as string,
        guid: top.guid as string,
        category: 'audiobooks',
        protocol: (top.protocol as string) ?? 'usenet',
      });
      return { grabbed: true, title: top.title as string };
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
      queryClient.invalidateQueries({ queryKey: ['downloads'] });
    },
  });
}

/**
 * Manually email an imported book to the Kindle address configured
 * in the backend env. 503 if Send-to-Kindle isn't configured; 400 if
 * the book has no imported file path yet.
 */
export function useSendToKindle() {
  return useMutation<
    { book_id: number; title: string; to: string; format: string; size_bytes: number },
    Error,
    number
  >({
    mutationFn: (bookId) =>
      api.post(`/books/${bookId}/send-to-kindle`).then((r) => r.data?.data ?? r.data),
  });
}

/**
 * Bulk action: trigger the search_missing scheduler manually.
 * Walks every monitored book + audiobook with status=wanted, scores
 * indexer results, auto-grabs (or just records candidates if
 * auto_download_wanted is off). Returns immediately — actual work
 * happens in the background.
 */
export function useRunSearchMissing() {
  const queryClient = useQueryClient();
  return useMutation<
    { status: string; queued?: number; note?: string; auto_download?: boolean },
    Error,
    void
  >({
    mutationFn: () =>
      api.post('/system/search-missing/run').then((r) => r.data?.data ?? r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['books'] });
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
      queryClient.invalidateQueries({ queryKey: ['downloads'] });
    },
  });
}
