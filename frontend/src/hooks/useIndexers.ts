import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Indexer management hooks — the REAL CRUD over /api/indexers
 * (backend/app/routers/indexers.py). The DB Indexer table is now the
 * source of truth the search pipeline fans out across
 * (backend/app/services/indexer_config.py).
 *
 * Contract notes that shape this layer:
 *  - IndexerCreate ONLY accepts {name,url,api_key,type,protocol,enabled,
 *    priority}. Extra columns (categories, supports_books/audiobooks,
 *    api_path) are NOT settable on POST — but PATCH takes a raw dict and
 *    setattrs ANY model attr. So we create, then PATCH the residual fields.
 *  - There is no `prowlarr` IndexerType enum. Prowlarr is modeled as a
 *    `newznab` row whose api_path is the sentinel "__prowlarr__", which the
 *    search layer routes through ProwlarrClient. We expose a friendly
 *    "prowlarr" KIND in the UI and translate on write.
 *  - categories is a JSON-array string column.
 */

// Sentinel mirrored from backend/app/services/indexer_config.py.
export const PROWLARR_MARKER = '__prowlarr__';

/** What the UI lets the user pick. Maps onto backend type/api_path. */
export type IndexerKind = 'newznab' | 'prowlarr';

export interface Indexer {
  id: number;
  name: string;
  url: string;
  api_key: string | null;
  type: 'newznab' | 'torznab' | 'rss';
  protocol: 'usenet' | 'torrent';
  enabled: boolean;
  priority: number;
  supports_books: boolean;
  supports_audiobooks: boolean;
  last_error: string | null;
  created_at: string;
  // api_path + categories aren't in IndexerResponse, so they won't come
  // back from GET. We keep them optional for the write path only.
  api_path?: string;
  categories?: string | null;
}

export interface IndexerFormValues {
  name: string;
  kind: IndexerKind;
  url: string;
  api_key: string;
  /** Comma/space separated category IDs, e.g. "7020, 3030". */
  categories: string;
  enabled: boolean;
  priority: number;
  supports_books: boolean;
  supports_audiobooks: boolean;
}

export interface TestResult {
  success: boolean;
  error?: string;
  indexer_id: number;
  capabilities?: {
    server?: Record<string, string>;
    limits?: Record<string, string>;
    searching?: Record<string, Record<string, string>>;
    categories?: Array<Record<string, unknown>>;
  };
}

const unwrap = <T,>(r: { data?: unknown }): T => {
  const data = r.data;
  return typeof data === 'object' && data !== null && 'data' in data
    ? (data as { data?: T }).data as T
    : data as T;
};

/** Derive the friendly UI kind from a persisted row. */
export function kindOf(ix: Indexer): IndexerKind {
  return ix.api_path === PROWLARR_MARKER ? 'prowlarr' : 'newznab';
}

/** Normalise the comma/space list into a clean string[] of category IDs. */
function parseCategories(raw: string): string[] {
  return raw
    .split(/[,\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function useIndexers() {
  return useQuery<Indexer[]>({
    queryKey: ['indexers'],
    queryFn: () =>
      api.get('/indexers').then((r) => {
        const d = unwrap<Indexer[] | { items?: Indexer[] }>(r);
        return Array.isArray(d) ? d : d?.items ?? [];
      }),
    retry: false,
    staleTime: 30_000,
  });
}

/**
 * Create an indexer. POST persists only the IndexerCreate fields; we then
 * PATCH the residual columns (api_path for Prowlarr, categories, the two
 * `supports_*` flags) in a second call so the row is fully configured.
 */
export function useCreateIndexer() {
  const qc = useQueryClient();
  return useMutation<Indexer, Error, IndexerFormValues>({
    mutationFn: async (v) => {
      const created: Indexer = await api
        .post('/indexers', {
          name: v.name,
          url: v.url,
          api_key: v.api_key || null,
          type: 'newznab',
          protocol: 'usenet',
          enabled: v.enabled,
          priority: v.priority,
        })
        .then((r) => unwrap<Indexer>(r));

      // Second pass: fields IndexerCreate can't carry.
      const residual: Record<string, unknown> = {
        api_path: v.kind === 'prowlarr' ? PROWLARR_MARKER : '/api',
        categories: JSON.stringify(parseCategories(v.categories)),
        supports_books: v.supports_books,
        supports_audiobooks: v.supports_audiobooks,
      };
      return api.patch(`/indexers/${created.id}`, residual).then((r) => unwrap<Indexer>(r));
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['indexers'] }),
  });
}

/** Edit an existing indexer. One PATCH carries everything (raw-dict route). */
export function useUpdateIndexer() {
  const qc = useQueryClient();
  return useMutation<Indexer, Error, { id: number; values: IndexerFormValues }>({
    mutationFn: ({ id, values: v }) =>
      api
        .patch(`/indexers/${id}`, {
          name: v.name,
          url: v.url,
          // '********' is the backend's mask sentinel — leave key unchanged
          api_key: v.api_key === '********' ? undefined : v.api_key || null,
          enabled: v.enabled,
          priority: v.priority,
          api_path: v.kind === 'prowlarr' ? PROWLARR_MARKER : '/api',
          categories: JSON.stringify(parseCategories(v.categories)),
          supports_books: v.supports_books,
          supports_audiobooks: v.supports_audiobooks,
        })
        .then((r) => unwrap<Indexer>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['indexers'] }),
  });
}

/** Quick enable/disable without opening the editor. */
export function useToggleIndexer() {
  const qc = useQueryClient();
  return useMutation<Indexer, Error, { id: number; enabled: boolean }>({
    mutationFn: ({ id, enabled }) =>
      api.patch(`/indexers/${id}`, { enabled }).then((r) => unwrap<Indexer>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['indexers'] }),
  });
}

export function useDeleteIndexer() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => api.delete(`/indexers/${id}`).then(() => undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['indexers'] }),
  });
}

/** POST /indexers/{id}/test — backend returns {success, capabilities|error}. */
export function useTestIndexer() {
  return useMutation<TestResult, Error, number>({
    mutationFn: (id) => api.post(`/indexers/${id}/test`).then((r) => unwrap<TestResult>(r)),
  });
}
