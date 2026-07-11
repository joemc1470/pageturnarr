import { useBooks, useAudioBooks, type Book, type AudioBook } from './useBooks';
import {
  useDeleteBook,
  useToggleMonitorBook,
  useSearchAndGrabBook,
  useSendToKindle,
  useDeleteAudiobook,
  useToggleMonitorAudiobook,
  useSearchAndGrabAudiobook,
} from './useBookActions';
import type { MediaKind, MediaItem } from '../components/shared/media/media';

/**
 * Media-parameterized facades over the per-type hooks, so the shared
 * Library / Wanted / AuthorDetail surfaces can branch on a single
 * `media: 'book' | 'audio'` prop instead of importing two parallel hook sets.
 *
 * These are thin: each just selects the book or audiobook variant. The
 * underlying mutations (and their query invalidations) are unchanged.
 */

/** List query for the chosen media. Always calls both hooks (hooks rules), returns the relevant one. */
export function useMediaItems(media: MediaKind) {
  const books = useBooks();
  const audio = useAudioBooks();
  return media === 'audio' ? audio : books;
}

interface ToggleOpts {
  onSuccess?: () => void;
  onError?: (err: Error) => void;
  onSettled?: () => void;
}

export function useToggleMonitorMedia(media: MediaKind) {
  const toggleBook = useToggleMonitorBook();
  const toggleAudio = useToggleMonitorAudiobook();
  const active = media === 'audio' ? toggleAudio : toggleBook;
  return {
    ...active,
    /** Unified signature regardless of media; forwards mutate callbacks. */
    run: (item: MediaItem, monitored: boolean, opts?: ToggleOpts) =>
      media === 'audio'
        ? toggleAudio.mutate({ id: item.id, monitored }, opts)
        : toggleBook.mutate({ bookId: item.id, monitored }, opts),
  };
}

export function useDeleteMedia(media: MediaKind) {
  const deleteBook = useDeleteBook();
  const deleteAudio = useDeleteAudiobook();
  return media === 'audio' ? deleteAudio : deleteBook;
}

export function useSearchAndGrabMedia(media: MediaKind) {
  const grabBook = useSearchAndGrabBook();
  const grabAudio = useSearchAndGrabAudiobook();
  return media === 'audio' ? grabAudio : grabBook;
}

/** Send-to-Kindle is books-only; re-exported here for symmetry of imports. */
export { useSendToKindle };

export type { Book, AudioBook };
