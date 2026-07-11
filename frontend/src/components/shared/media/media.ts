import type { Book, AudioBook } from '../../../hooks/useBooks';

/**
 * The single source of truth for the book ↔ audiobook duality.
 *
 * Every Library / Grid / ListRow / Detail surface used to exist twice —
 * once for `Book` and once for `AudioBook` — with ~80% identical markup
 * and a different accent colour. This module collapses that into one
 * `MediaKind` discriminator plus a descriptor table, so the parameterized
 * components can branch on data instead of being copy-pasted.
 */
export type MediaKind = 'book' | 'audio';

/** The union the shared components operate over. */
export type MediaItem = Book | AudioBook;

export interface MediaConfig {
  kind: MediaKind;
  /** Plural noun, lower-case ("books" / "audiobooks"). */
  noun: string;
  /** Singular noun, lower-case ("book" / "audiobook"). */
  nounSingular: string;
  /** Title-case label for headers ("Books" / "Audiobooks"). */
  label: string;
  /** Button variant + accent token name. */
  variant: 'book' | 'audio';
  /** Raw CSS custom-property for the accent (for inline styling). */
  accentVar: string;
  /** Base route segment ("/books" / "/audio"). */
  basePath: string;
  /** react-query key for the list query. */
  queryKey: 'books' | 'audiobooks';
}

export const MEDIA: Record<MediaKind, MediaConfig> = {
  book: {
    kind: 'book',
    noun: 'books',
    nounSingular: 'book',
    label: 'Books',
    variant: 'book',
    accentVar: 'var(--accent)',
    basePath: '/books',
    queryKey: 'books',
  },
  audio: {
    kind: 'audio',
    noun: 'audiobooks',
    nounSingular: 'audiobook',
    label: 'Audiobooks',
    variant: 'audio',
    accentVar: 'var(--accent-purple)',
    basePath: '/audio',
    queryKey: 'audiobooks',
  },
};

export function isAudio(item: MediaItem): item is AudioBook {
  return 'narrator' in item || 'duration' in item || 'asin' in item;
}
