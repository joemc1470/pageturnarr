import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Quality-profile management hooks.
 *
 * Mirrors the backend CRUD at /api/quality-profiles (see
 * backend/app/routers/quality_profiles.py). The ladder is an ORDERED list
 * of {quality, allowed, position, media_kind}; HIGHER position == MORE
 * preferred. PATCH with `items` REPLACES the whole ladder.
 *
 * The new router returns raw model JSON (not the legacy {data:…} envelope),
 * but we unwrap defensively so this keeps working if a response interceptor
 * ever wraps it.
 */

export type MediaKind = 'book' | 'audio' | 'both';

// Canonical quality vocabularies — kept in sync with
// backend/app/models/quality_profile.py (BOOK_QUALITIES / AUDIO_QUALITIES).
export const BOOK_QUALITIES = ['epub', 'azw3', 'mobi', 'pdf', 'cbz', 'cbr'] as const;
export const AUDIO_QUALITIES = ['flac', 'm4b', 'm4a', 'mp3', 'aac'] as const;

export function qualitiesFor(kind: MediaKind): string[] {
  if (kind === 'audio') return [...AUDIO_QUALITIES];
  return [...BOOK_QUALITIES];
}

export interface QualityItem {
  /** Only present on items already persisted by the backend. */
  id?: number;
  quality: string;
  allowed: boolean;
  position: number;
  media_kind: MediaKind;
}

export interface QualityProfile {
  id: number;
  name: string;
  media_kind: MediaKind;
  cutoff: string | null;
  upgrade_allowed: boolean;
  is_default: boolean;
  items: QualityItem[];
  created_at: string;
  updated_at: string;
}

export interface QualityProfileWritePayload {
  name: string;
  media_kind: MediaKind;
  cutoff: string | null;
  upgrade_allowed: boolean;
  is_default?: boolean;
  // Ordered ladder. On create, omit to let the backend seed a default
  // ladder; we always send it from the editor so what-you-see persists.
  items?: Array<Omit<QualityItem, 'id'>>;
}

const unwrap = <T,>(r: { data?: unknown }): T => {
  const data = r.data;
  return typeof data === 'object' && data !== null && 'data' in data
    ? (data as { data?: T }).data as T
    : data as T;
};

export function useQualityProfiles() {
  return useQuery<QualityProfile[]>({
    queryKey: ['quality-profiles'],
    queryFn: () =>
      api.get('/quality-profiles').then((r) => {
        const d = unwrap<QualityProfile[] | { items?: QualityProfile[] }>(r);
        return Array.isArray(d) ? d : d?.items ?? [];
      }),
    retry: false,
    staleTime: 30_000,
  });
}

export function useCreateQualityProfile() {
  const qc = useQueryClient();
  return useMutation<QualityProfile, Error, QualityProfileWritePayload>({
    mutationFn: (payload) =>
      api.post('/quality-profiles', payload).then((r) => unwrap<QualityProfile>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['quality-profiles'] }),
  });
}

export function useUpdateQualityProfile() {
  const qc = useQueryClient();
  return useMutation<
    QualityProfile,
    Error,
    { id: number; patch: Partial<QualityProfileWritePayload> }
  >({
    mutationFn: ({ id, patch }) =>
      api.patch(`/quality-profiles/${id}`, patch).then((r) => unwrap<QualityProfile>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['quality-profiles'] }),
  });
}

export function useDeleteQualityProfile() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => api.delete(`/quality-profiles/${id}`).then(() => undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['quality-profiles'] }),
  });
}
