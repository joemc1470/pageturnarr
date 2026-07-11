import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Author detail (full record, including image_url + biography).
 * The /api/authors list endpoint returns these fields too, but a single
 * fetch by id is faster on detail pages and lets us show the most up
 * to date data after a monitor-toggle without invalidating the whole
 * list query.
 */
export interface AuthorDetailRecord {
  id: number;
  name: string;
  sort_name?: string;
  biography?: string;
  image_url?: string;
  openlibrary_id?: string;
  monitored: boolean;
  created_at?: string;
  updated_at?: string;
}

export function useAuthor(authorId: number | null) {
  return useQuery<AuthorDetailRecord>({
    queryKey: ['author', authorId],
    enabled: authorId !== null,
    queryFn: () =>
      api.get(`/authors/${authorId}`).then((r) => r.data?.data ?? r.data),
    retry: false,
    staleTime: 30_000,
  });
}

export function useToggleMonitorAuthor() {
  const queryClient = useQueryClient();
  return useMutation<
    { author_id: number; monitored: boolean },
    Error,
    { authorId: number; monitored: boolean }
  >({
    // Backend takes `monitored` as a query param, not a body, so use
    // axios `params` rather than POST body.
    mutationFn: ({ authorId, monitored }) =>
      api
        .post(`/authors/${authorId}/monitor`, null, { params: { monitored } })
        .then((r) => r.data?.data ?? r.data),
    onSuccess: (_data, vars) => {
      queryClient.invalidateQueries({ queryKey: ['authors'] });
      queryClient.invalidateQueries({ queryKey: ['author', vars.authorId] });
    },
  });
}

export function useDeleteAuthor() {
  const queryClient = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => api.delete(`/authors/${id}`).then(() => undefined),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['authors'] });
      queryClient.invalidateQueries({ queryKey: ['books'] });
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
    },
  });
}
