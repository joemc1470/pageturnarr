import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Generic key/value settings store (backend/app/routers/settings.py):
 * GET /settings?section=... lists rows, PUT /settings/{key} upserts one.
 * Used here for the qBittorrent client config + protocol preference, which
 * (unlike SABnzbd) are user-editable rather than env-configured at startup.
 */

const SECTION = 'torrent';

export const PROTOCOL_PREFERENCES = [
  'prefer-usenet',
  'prefer-torrent',
  'usenet-only',
  'torrent-only',
] as const;
export type ProtocolPreference = (typeof PROTOCOL_PREFERENCES)[number];

export interface SettingRecord {
  key: string;
  value: string | null;
  description: string | null;
  section: string | null;
}

export function useTorrentSettings() {
  return useQuery<SettingRecord[]>({
    queryKey: ['settings', SECTION],
    queryFn: () =>
      api
        .get<SettingRecord[]>('/settings', { params: { section: SECTION } })
        .then((r) => (Array.isArray(r.data) ? r.data : [])),
    retry: false,
    staleTime: 30_000,
  });
}

export function useUpdateSetting() {
  const qc = useQueryClient();
  return useMutation<SettingRecord, Error, { key: string; value: string }>({
    mutationFn: ({ key, value }) =>
      api
        .put<SettingRecord>(`/settings/${key}`, null, { params: { value, section: SECTION } })
        .then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings', SECTION] }),
  });
}
