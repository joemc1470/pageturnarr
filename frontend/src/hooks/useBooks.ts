import { useQuery } from '@tanstack/react-query';
import api from '../api/client';

export interface Book {
  id: number;
  title: string;
  author: string;
  cover_url?: string;
  status: 'imported' | 'wanted' | 'downloading' | 'missing';
  // Normalised display fields (derived from backend)
  year?: number;
  isbn?: string;       // normalised from isbn_13
  pages?: number;      // normalised from page_count
  file_path?: string;  // normalised from path
  // Raw backend fields (preserved for completeness)
  publish_date?: string;
  isbn_13?: string;
  page_count?: number;
  path?: string;
  author_id?: number;
  monitored?: boolean;
  description?: string;
  publisher?: string;
  created_at?: string;
  updated_at?: string;
}

export interface AudioBook {
  id: number;
  title: string;
  author: string;
  cover_url?: string;
  status: 'imported' | 'wanted' | 'downloading' | 'missing';
  narrator?: string;
  // Normalised display fields
  duration?: string;   // normalised from duration_seconds
  year?: number;       // normalised from publish_date
  file_path?: string;  // normalised from path
  // Raw backend fields
  duration_seconds?: number;
  publish_date?: string;
  path?: string;
  author_id?: number;
  asin?: string;
  monitored?: boolean;
  description?: string;
  publisher?: string;
  created_at?: string;
  updated_at?: string;
}

function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

type RawRecord = Record<string, unknown>;

function normalizeBook(raw: RawRecord): Book {
  const publishDate = raw.publish_date as string | undefined;
  const publishYear = publishDate
    ? parseInt(publishDate.substring(0, 4))
    : undefined;
  return {
    ...raw,
    id: raw.id as number,
    title: raw.title as string,
    author: raw.author as string,
    status: raw.status as Book['status'],
    year: publishYear ?? (raw.year as number | undefined),
    isbn: (raw.isbn_13 ?? raw.isbn) as string | undefined,
    pages: (raw.page_count ?? raw.pages) as number | undefined,
    file_path: (raw.path ?? raw.file_path) as string | undefined,
  };
}

function normalizeAudioBook(raw: RawRecord): AudioBook {
  const publishDate = raw.publish_date as string | undefined;
  const publishYear = publishDate
    ? parseInt(publishDate.substring(0, 4))
    : undefined;
  return {
    ...raw,
    id: raw.id as number,
    title: raw.title as string,
    author: raw.author as string,
    status: raw.status as AudioBook['status'],
    year: publishYear ?? (raw.year as number | undefined),
    duration: raw.duration_seconds
      ? formatDuration(raw.duration_seconds as number)
      : (raw.duration as string | undefined),
    file_path: (raw.path ?? raw.file_path) as string | undefined,
  };
}
export interface Author {
  id: number;
  name: string;
  sort_name?: string;
}

export function useAuthors() {
  return useQuery<Author[]>({
    queryKey: ['authors'],
    queryFn: () =>
      api.get('/authors?per_page=2000').then((r) => {
        const d = r.data;
        if (Array.isArray(d)) return d;
        if (d?.items && Array.isArray(d.items)) return d.items;
        return [];
      }),
    retry: false,
    staleTime: 60_000,
  });
}

export function useBooks() {
  return useQuery<Book[]>({
    queryKey: ['books'],
    queryFn: () =>
      api.get('/books?per_page=2000').then((r) => {
        const d = r.data;
        let items: RawRecord[] = [];
        if (Array.isArray(d)) items = d;
        else if (d?.items && Array.isArray(d.items)) items = d.items;
        else if (d?.books && Array.isArray(d.books)) items = d.books;
        return items.map(normalizeBook);
      }),
    retry: false,
    staleTime: 30_000,
  });
}

export function useAudioBooks() {
  return useQuery<AudioBook[]>({
    queryKey: ['audiobooks'],
    queryFn: () =>
      api.get('/audiobooks?per_page=2000').then((r) => {
        const d = r.data;
        let items: RawRecord[] = [];
        if (Array.isArray(d)) items = d;
        else if (d?.items && Array.isArray(d.items)) items = d.items;
        else if (d?.audiobooks && Array.isArray(d.audiobooks)) items = d.audiobooks;
        return items.map(normalizeAudioBook);
      }),
    retry: false,
    staleTime: 30_000,
  });
}
