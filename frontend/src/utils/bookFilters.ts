/**
 * Heuristics for filtering an author's bibliography.
 *
 * OpenLibrary returns every translation, edition, and box-set as a
 * separate "work", so a freshly-seeded Sanderson page has 195 entries
 * including Polish/Hebrew/Japanese editions, omnibuses, and combined
 * volumes. These helpers strip the noise so the default view shows
 * only the canonical English titles.
 */

const NON_LATIN_RANGES: Array<[number, number]> = [
  [0x0590, 0x05ff], // Hebrew
  [0x0600, 0x06ff], // Arabic
  [0x0700, 0x074f], // Syriac
  [0x0900, 0x097f], // Devanagari
  [0x0e00, 0x0e7f], // Thai
  [0x0400, 0x04ff], // Cyrillic
  [0x0500, 0x052f], // Cyrillic supplement
  [0x4e00, 0x9fff], // CJK Unified Ideographs
  [0x3040, 0x309f], // Hiragana
  [0x30a0, 0x30ff], // Katakana
  [0xac00, 0xd7af], // Hangul syllables
];

function inRange(code: number, ranges: typeof NON_LATIN_RANGES): boolean {
  for (const [lo, hi] of ranges) {
    if (code >= lo && code <= hi) return true;
  }
  return false;
}

/**
 * True if more than 25% of letters in `title` fall in non-Latin
 * script ranges. Catches Hebrew / Cyrillic / CJK / etc. Does NOT
 * catch e.g. Polish or Turkish titles that use Latin script with
 * diacritics — those slip through and the user can manually
 * un-monitor them.
 */
export function isNonLatinTitle(title: string): boolean {
  if (!title) return false;
  let total = 0;
  let nonLatin = 0;
  for (const ch of title) {
    const code = ch.codePointAt(0)!;
    if (code < 0x0030) continue; // skip whitespace + punctuation
    total++;
    if (inRange(code, NON_LATIN_RANGES)) nonLatin++;
  }
  if (total === 0) return false;
  return nonLatin / total > 0.25;
}

const COLLECTION_PATTERNS: RegExp[] = [
  /\bomnibus\b/i,
  /\btrilogy\b/i,
  /\b(complete|whole)\s+(collection|series|saga|set)\b/i,
  /\bbox(ed)?\s*set\b/i,
  /\bbundle\b/i,
  /\banthology\b/i,
  /\bcollected\s+(works|stories|novels|tales)\b/i,
  /\b(books?|volumes?|vols?)\s+\d+\s*[-–—]\s*\d+\b/i,
  /\b\d+\s*[-–—]\s*\d+\b.*\bbook\b/i,
  /\b(sampler|preview)\b/i,
];

/**
 * True if the title looks like a multi-volume collection rather than
 * a single book. Catches "Mistborn Trilogy", "Stormlight Archive Books
 * 1-3", "The Complete Saga", etc.
 */
export function isCollectionTitle(title: string): boolean {
  if (!title) return false;
  return COLLECTION_PATTERNS.some((re) => re.test(title));
}

export type BookSortMode = 'year_desc' | 'year_asc' | 'title_asc' | 'title_desc';

interface SortableBook {
  title: string;
  year?: number;
}

export function sortBooks<T extends SortableBook>(
  books: T[],
  mode: BookSortMode
): T[] {
  const arr = books.slice();
  switch (mode) {
    case 'year_desc':
      return arr.sort((a, b) => (b.year ?? 0) - (a.year ?? 0) || a.title.localeCompare(b.title));
    case 'year_asc':
      return arr.sort((a, b) => (a.year ?? 0) - (b.year ?? 0) || a.title.localeCompare(b.title));
    case 'title_asc':
      return arr.sort((a, b) => a.title.localeCompare(b.title));
    case 'title_desc':
      return arr.sort((a, b) => b.title.localeCompare(a.title));
  }
}

export interface FilterState {
  showForeign: boolean;
  showCollections: boolean;
  sort: BookSortMode;
}

export const DEFAULT_FILTER: FilterState = {
  showForeign: false,
  showCollections: false,
  sort: 'year_desc',
};

export function applyFilters<T extends SortableBook>(
  books: T[],
  state: FilterState
): T[] {
  const filtered = books.filter((b) => {
    if (!state.showForeign && isNonLatinTitle(b.title)) return false;
    if (!state.showCollections && isCollectionTitle(b.title)) return false;
    return true;
  });
  return sortBooks(filtered, state.sort);
}
