import React, { useState } from 'react';
import { Mic, Clock, Search, Eye, EyeOff, Trash2, Loader2, Send } from 'lucide-react';
import { clsx } from 'clsx';
import { StatusBadge } from '../StatusBadge';
import { Cover } from '../Cover';
import type { MediaItem, MediaKind } from './media';
import type { Book, AudioBook } from '../../../hooks/useBooks';

interface MediaListRowProps {
  item: MediaItem;
  media: MediaKind;
  onClick?: (item: MediaItem) => void;
  onSearchNow?: (item: MediaItem) => void;
  onToggleMonitor?: (item: MediaItem) => void;
  onRemove?: (item: MediaItem) => void;
  /** Book-only — emailing an imported epub/azw3 to Kindle. */
  onSendToKindle?: (item: Book) => void;
  pendingActionId?: number | null;
}

/**
 * Row-based list variant, parameterized over book | audio.
 *
 * Functional theme (matches AuthorRow + the Activity tables): a flat list row
 * with a hairline `border-b`, a small Cover thumbnail, title + meta, a dot+label
 * status, and an always-visible neutral monitor toggle so per-item opt-out stays
 * one click. Secondary actions (search-now, send-to-kindle, remove) are calm
 * ghost icon-buttons revealed on hover — no saturated fills, no spring.
 */
export const MediaListRow: React.FC<MediaListRowProps> = ({
  item,
  media,
  onClick,
  onSearchNow,
  onToggleMonitor,
  onRemove,
  onSendToKindle,
  pendingActionId,
}) => {
  const [confirmRemove, setConfirmRemove] = useState(false);
  const isPending = pendingActionId === item.id;
  const monitored = item.monitored !== false;
  const audio = media === 'audio';
  const asAudio = audio ? (item as AudioBook) : null;
  const asBook = !audio ? (item as Book) : null;

  const stop = (e: React.MouseEvent) => e.stopPropagation();

  return (
    <div
      onClick={() => onClick?.(item)}
      className="group flex items-center gap-3 px-3 h-16 border-b border-border last:border-b-0 hover:bg-white/[0.02] transition-colors duration-150 cursor-pointer"
    >
      {/* Cover thumbnail */}
      <Cover src={item.cover_url} alt={item.title} kind={audio ? 'audio' : 'book'} size="thumb" />

      {/* Title + meta */}
      <div className="flex-1 min-w-0">
        <p className="text-card-title font-medium text-text-primary truncate leading-snug">
          {item.title}
        </p>
        <div className="flex items-center gap-2 text-micro text-text-tertiary mt-0.5 tabular-nums">
          {item.year && <span>{item.year}</span>}
          {/* Book meta: ISBN + pages */}
          {asBook && (
            <>
              {item.year && asBook.isbn && <span>·</span>}
              {asBook.isbn && <span className="font-mono">{asBook.isbn}</span>}
              {asBook.pages && (
                <>
                  <span>·</span>
                  <span>{asBook.pages} pages</span>
                </>
              )}
            </>
          )}
          {/* Audio meta: narrator + duration */}
          {asAudio?.narrator && (
            <>
              {item.year && <span>·</span>}
              <span className="inline-flex items-center gap-0.5 text-audio">
                <Mic size={9} /> {asAudio.narrator}
              </span>
            </>
          )}
          {asAudio?.duration && (
            <>
              <span>·</span>
              <span className="inline-flex items-center gap-0.5">
                <Clock size={9} /> {asAudio.duration}
              </span>
            </>
          )}
        </div>
      </div>

      {/* Status badge */}
      <div className="flex-shrink-0">
        <StatusBadge status={item.status} />
      </div>

      {/* Always-visible monitor toggle — neutral chip, dot of intent in the icon */}
      {onToggleMonitor && (
        <button
          onClick={(e) => {
            stop(e);
            onToggleMonitor(item);
          }}
          disabled={isPending}
          title={monitored ? `Stop monitoring this ${audio ? 'audiobook' : 'book'}` : `Start monitoring this ${audio ? 'audiobook' : 'book'}`}
          className={clsx(
            'flex-shrink-0 inline-flex items-center gap-1.5 h-7 px-2.5 rounded-md text-xs font-medium border transition-colors duration-150 disabled:opacity-40',
            monitored
              ? 'border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated'
              : 'border-border text-text-tertiary hover:text-text-secondary hover:bg-bg-elevated',
          )}
        >
          {isPending ? (
            <Loader2 size={12} className="animate-spin" />
          ) : monitored ? (
            <Eye size={12} className="text-accent-green" />
          ) : (
            <EyeOff size={12} />
          )}
          {monitored ? 'Monitored' : 'Off'}
        </button>
      )}

      {/* Hover actions: search-now / send-to-kindle (books) / remove — ghost icons */}
      <div className="flex-shrink-0 flex items-center gap-0.5 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity duration-150">
        {onSearchNow && item.status !== 'imported' && (
          <button
            onClick={(e) => {
              stop(e);
              onSearchNow(item);
            }}
            disabled={isPending}
            title="Search & grab now"
            aria-label="Search & grab now"
            className="p-1.5 rounded-md text-text-tertiary hover:text-accent hover:bg-bg-elevated transition-colors duration-150 disabled:opacity-40"
          >
            <Search size={15} />
          </button>
        )}
        {asBook && onSendToKindle && item.status === 'imported' && (
          <button
            onClick={(e) => {
              stop(e);
              onSendToKindle(asBook);
            }}
            disabled={isPending}
            title="Send to Kindle"
            aria-label="Send to Kindle"
            className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150 disabled:opacity-40"
          >
            <Send size={15} />
          </button>
        )}
        {onRemove && (
          <button
            onClick={(e) => {
              stop(e);
              if (confirmRemove) {
                onRemove(item);
                setConfirmRemove(false);
              } else {
                setConfirmRemove(true);
                setTimeout(() => setConfirmRemove(false), 3000);
              }
            }}
            disabled={isPending}
            title={confirmRemove ? 'Click again to confirm' : 'Remove from library'}
            aria-label={confirmRemove ? 'Click again to confirm removal' : 'Remove from library'}
            className={clsx(
              'p-1.5 rounded-md transition-colors duration-150 disabled:opacity-40',
              confirmRemove
                ? 'text-accent-red bg-accent-red/10'
                : 'text-text-tertiary hover:text-accent-red hover:bg-accent-red/10',
            )}
          >
            <Trash2 size={15} />
          </button>
        )}
      </div>
    </div>
  );
};

export default MediaListRow;
