import { useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

export interface OpenLibraryResult {
  key: string; // e.g. "/works/OL45804W"
  title: string;
  author_name?: string[];
  first_publish_year?: number;
  isbn?: string[];
  cover_i?: number;
  cover_url?: string;
  publisher?: string[];
  number_of_pages_median?: number;
  subject?: string[];
}

/** Frontend-friendly payload; mutationFn converts to backend schema */
export interface AddBookPayload {
  title: string;
  author: string;
  year?: number;
  isbn?: string;
  cover_url?: string;
  publisher?: string;
  pages?: number;
  description?: string;
  monitored?: boolean;
  /** Optional quality profile; null/undefined => backend uses the default. */
  quality_profile_id?: number | null;
}

/** Frontend-friendly payload; mutationFn converts to backend schema */
export interface AddAudiobookPayload {
  title: string;
  author: string;
  narrator?: string;
  duration?: string;
  year?: number;
  asin?: string;
  cover_url?: string;
  publisher?: string;
  description?: string;
  monitored?: boolean;
  /** Optional quality profile; null/undefined => backend uses the default. */
  quality_profile_id?: number | null;
}

export function useSearchOpenLibrary() {
  return useMutation<OpenLibraryResult[], Error, { query: string; type?: 'books' | 'audiobooks'; searchBy?: 'title' | 'author' }>({
    mutationFn: async ({ query, type, searchBy }) => {
      const endpoint = type === 'audiobooks' ? '/search/audiobooks' : '/search/books';
      const params: Record<string, string | number> = { q: query, limit: 50 };
      if (searchBy === 'author') params.field = 'author';
      const res = await api.get(endpoint, { params });
      const results = res.data ?? [];
      // Normalise backend SearchResult → OpenLibraryResult shape
      return results.map((r: Record<string, unknown>) => ({
        key: r.external_id ?? r.key ?? '',
        title: r.title ?? '',
        author_name: r.author ? [r.author] : r.author_name ?? [],
        first_publish_year: r.publish_date
          ? parseInt(String(r.publish_date))
          : (r.year ?? r.first_publish_year) as number | undefined,
        isbn: r.isbn_13 ? [r.isbn_13] : r.isbn ? [r.isbn] : r.isbn_list ?? [],
        cover_i: r.cover_i,
        cover_url: r.cover_url ?? undefined,
        publisher: r.publisher ? [r.publisher] : r.publishers ?? [],
        number_of_pages_median: r.page_count ?? r.pages ?? r.number_of_pages_median,
        subject: r.subject ?? [],
      }));
    },
  });
}

/**
 * Convert frontend AddBookPayload → backend BookCreate schema.
 * Backend uses: publish_date (date string), isbn_13, page_count, author_id.
 * We pass author_name so the backend can upsert an Author row and link it.
 */
function toBookCreate(p: AddBookPayload) {
  return {
    title: p.title,
    author_name: p.author || undefined,
    description: p.description,
    cover_url: p.cover_url,
    publisher: p.publisher,
    publish_date: p.year ? `${p.year}-01-01` : undefined,
    isbn_13: p.isbn,
    page_count: p.pages,
    monitored: p.monitored ?? true,
    quality_profile_id: p.quality_profile_id ?? undefined,
  };
}

/**
 * Convert frontend AddAudiobookPayload → backend AudiobookCreate schema.
 * Backend uses: publish_date (date string), duration_seconds (integer), author_id.
 */
function toAudiobookCreate(p: AddAudiobookPayload) {
  return {
    title: p.title,
    author_name: p.author || undefined,
    narrator: p.narrator,
    description: p.description,
    cover_url: p.cover_url,
    publisher: p.publisher,
    publish_date: p.year ? `${p.year}-01-01` : undefined,
    asin: p.asin,
    monitored: p.monitored ?? true,
    quality_profile_id: p.quality_profile_id ?? undefined,
    // duration is a human string (e.g. "10h 53m") — skip, no duration_seconds available
  };
}

export function useAddBook() {
  const queryClient = useQueryClient();
  return useMutation<{ id: number }, Error, AddBookPayload>({
    mutationFn: (payload) =>
      api.post('/books', toBookCreate(payload)).then((r) => r.data?.data ?? r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['books'] });
    },
  });
}

export function useAddAudiobook() {
  const queryClient = useQueryClient();
  return useMutation<{ id: number }, Error, AddAudiobookPayload>({
    mutationFn: (payload) =>
      api.post('/audiobooks', toAudiobookCreate(payload)).then((r) => r.data?.data ?? r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
    },
  });
}

// ── Author search + add (monitoring flow) ──────────────────────────

export interface OpenLibraryAuthorResult {
  olid: string;
  name: string;
  birth_date?: string | null;
  death_date?: string | null;
  top_work?: string | null;
  work_count: number;
  cover_url?: string | null;
}

export interface AddAuthorResult {
  author: {
    id: number;
    name: string;
    openlibrary_id: string;
    monitored: boolean;
    media_types: string[];
  };
  seeded: number;
  seeded_audiobooks: number;
  already_present: number;
  total_works: number;
}

export type MonitorMediaType = 'books' | 'audiobooks' | 'both';

export function useSearchAuthors() {
  return useMutation<OpenLibraryAuthorResult[], Error, { query: string }>({
    mutationFn: async ({ query }) => {
      const res = await api.get('/search/authors', { params: { q: query, limit: 20 } });
      return res.data ?? [];
    },
  });
}

export function useAddAuthor() {
  const queryClient = useQueryClient();
  return useMutation<
    AddAuthorResult,
    Error,
    {
      olid: string;
      monitored?: boolean;
      seed_bibliography?: boolean;
      media_types?: string[];
    }
  >({
    mutationFn: async (payload) => {
      const res = await api.post('/authors/add-from-openlibrary', {
        olid: payload.olid,
        monitored: payload.monitored ?? true,
        seed_bibliography: payload.seed_bibliography ?? true,
        seed_limit: 200,
        media_types: payload.media_types ?? ['books'],
      });
      return res.data?.data ?? res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['authors'] });
      queryClient.invalidateQueries({ queryKey: ['books'] });
      queryClient.invalidateQueries({ queryKey: ['audiobooks'] });
    },
  });
}
