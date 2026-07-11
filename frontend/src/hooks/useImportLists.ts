import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Import-list management hooks — CRUD + sync over /api/import-lists
 * (backend/app/routers/import_lists.py). Import lists are Readarr-parity
 * recurring sources that pull works into the library as monitored + wanted.
 *
 * Contract notes that shape this layer:
 *  - Unlike indexers there is NO two-pass create. The router accepts the full
 *    shape on POST and PATCH: `source_config` is a real JSON object and
 *    `media_types` a real list — translated to TEXT/CSV columns server-side.
 *  - GET returns a plain JSON array (no {data:…} envelope), but we unwrap
 *    defensively in case a response interceptor ever wraps it.
 *  - PATCH is exclude_unset — only send the fields that changed; we send the
 *    whole form on save so what-you-see persists.
 *  - Sources are OpenLibrary-native (NOT Goodreads): an OpenLibrary list, an
 *    OpenLibrary subject, or another PageTurnarr instance's /api/books feed.
 */

/** Source kinds — mirrors backend ImportListType. */
export type ImportListType =
  | 'openlibrary_list'
  | 'openlibrary_subject'
  | 'pageturnarr_instance';

/** Monitor level newly added items get — mirrors ImportListMonitor. */
export type ImportListMonitor = 'all' | 'none';

/** Media kinds a list can create. Comma-joined server-side. */
export type ImportMediaType = 'books' | 'audiobooks';

export interface ImportList {
  id: number;
  name: string;
  type: ImportListType;
  enabled: boolean;
  /** Source-specific keys; shape depends on `type` (see SOURCE_FIELDS). */
  source_config: Record<string, string>;
  monitor: ImportListMonitor;
  quality_profile_id: number | null;
  auto_add: boolean;
  media_types: ImportMediaType[];
  last_synced_at: string | null;
  last_sync_status: string | null;
  created_at: string;
  updated_at: string;
}

/** Editor form state. Mirrors the writable shape 1:1. */
export interface ImportListFormValues {
  name: string;
  type: ImportListType;
  enabled: boolean;
  source_config: Record<string, string>;
  monitor: ImportListMonitor;
  quality_profile_id: number | null;
  auto_add: boolean;
  media_types: ImportMediaType[];
}

/** Result of a sync run — mirrors backend ImportListSyncResult. */
export interface ImportListSyncResult {
  import_list_id: number;
  name: string;
  resolved: number;
  added_books: number;
  added_audiobooks: number;
  excluded: number;
  already_present: number;
  auto_add: boolean;
  error: string | null;
}

const unwrap = <T,>(r: { data?: unknown }): T => {
  const data = r.data;
  return typeof data === 'object' && data !== null && 'data' in data
    ? (data as { data?: T }).data as T
    : data as T;
};

/**
 * Per-type source_config field descriptors. Drives the dynamic form so adding
 * a new source kind is a one-line change. `secret` masks the input.
 */
export interface SourceField {
  key: string;
  label: string;
  hint?: string;
  placeholder?: string;
  required?: boolean;
  secret?: boolean;
}

export const SOURCE_FIELDS: Record<ImportListType, SourceField[]> = {
  openlibrary_list: [
    {
      key: 'list_id',
      label: 'List ID',
      hint: 'The OpenLibrary list id, e.g. OL123456L',
      placeholder: 'OL123456L',
      required: true,
    },
    {
      key: 'username',
      label: 'Username',
      hint: 'Optional — the list owner, for /people/{user}/lists/{id}',
      placeholder: 'openlibrary_user',
    },
  ],
  openlibrary_subject: [
    {
      key: 'subject',
      label: 'Subject',
      hint: 'An OpenLibrary subject slug, e.g. science_fiction',
      placeholder: 'science_fiction',
      required: true,
    },
  ],
  pageturnarr_instance: [
    {
      key: 'url',
      label: 'Instance URL',
      hint: "Another PageTurnarr's base URL — its /api/books feed is pulled",
      placeholder: 'http://localhost:8000',
      required: true,
    },
    {
      key: 'api_key',
      label: 'API key',
      hint: 'Optional — if the source instance requires one',
      placeholder: '••••••••',
      secret: true,
    },
  ],
};

export const TYPE_LABELS: Record<ImportListType, string> = {
  openlibrary_list: 'OpenLibrary list',
  openlibrary_subject: 'OpenLibrary subject',
  pageturnarr_instance: 'PageTurnarr instance',
};

export function useImportLists() {
  return useQuery<ImportList[]>({
    queryKey: ['import-lists'],
    queryFn: () =>
      api.get('/import-lists').then((r) => {
        const d = unwrap<ImportList[] | { items?: ImportList[] }>(r);
        return Array.isArray(d) ? d : d?.items ?? [];
      }),
    retry: false,
    staleTime: 30_000,
  });
}

export function useCreateImportList() {
  const qc = useQueryClient();
  return useMutation<ImportList, Error, ImportListFormValues>({
    mutationFn: (v) => api.post('/import-lists', v).then((r) => unwrap<ImportList>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['import-lists'] }),
  });
}

export function useUpdateImportList() {
  const qc = useQueryClient();
  return useMutation<ImportList, Error, { id: number; values: ImportListFormValues }>({
    mutationFn: ({ id, values }) =>
      api.patch(`/import-lists/${id}`, values).then((r) => unwrap<ImportList>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['import-lists'] }),
  });
}

/** Quick enable/disable without opening the editor. */
export function useToggleImportList() {
  const qc = useQueryClient();
  return useMutation<ImportList, Error, { id: number; enabled: boolean }>({
    mutationFn: ({ id, enabled }) =>
      api.patch(`/import-lists/${id}`, { enabled }).then((r) => unwrap<ImportList>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['import-lists'] }),
  });
}

export function useDeleteImportList() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => api.delete(`/import-lists/${id}`).then(() => undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['import-lists'] }),
  });
}

/**
 * POST /import-lists/{id}/sync — resolve the source now. Returns a per-run
 * summary. Invalidates the list so last_synced_at / last_sync_status refresh.
 */
export function useSyncImportList() {
  const qc = useQueryClient();
  return useMutation<ImportListSyncResult, Error, number>({
    mutationFn: (id) => api.post(`/import-lists/${id}/sync`).then((r) => unwrap<ImportListSyncResult>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['import-lists'] }),
  });
}
