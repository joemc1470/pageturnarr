import React from 'react';
import { Clock, Mic } from 'lucide-react';
import { StatusBadge } from '../StatusBadge';
import { Cover } from '../Cover';
import type { MediaItem, MediaKind } from './media';
import type { AudioBook } from '../../../hooks/useBooks';

interface MediaCardProps {
  item: MediaItem;
  media: MediaKind;
  onClick?: (item: MediaItem) => void;
}

/**
 * Cover card for a single library item, parameterized over book | audio.
 *
 * Functional theme (matches AuthorCard): a small neutral Cover thumbnail, title,
 * author, and a dot+label status — no gradients, no spring, no blur overlays.
 * Hover just lifts the border + surface. The audio variant adds a quiet duration
 * line and a violet-tinted narrator line under the title.
 */
export const MediaCard: React.FC<MediaCardProps> = ({ item, media, onClick }) => {
  const audio = media === 'audio';
  const asAudio = audio ? (item as AudioBook) : null;

  return (
    <button
      type="button"
      onClick={() => onClick?.(item)}
      className="group flex flex-col gap-2 text-left rounded-md p-2 border border-transparent hover:border-border hover:bg-bg-secondary transition-colors duration-150"
    >
      <Cover src={item.cover_url} alt={item.title} kind={audio ? 'audio' : 'book'} size="grid" />

      <div className="flex flex-col gap-0.5 min-w-0">
        <p className="text-card-title font-medium text-text-primary truncate leading-snug">
          {item.title}
        </p>
        <p className="text-xs text-text-secondary truncate">{item.author}</p>

        {asAudio?.narrator && (
          <div className="flex items-center gap-1 min-w-0">
            <Mic size={10} className="text-audio flex-shrink-0" />
            <p className="text-micro text-audio truncate">{asAudio.narrator}</p>
          </div>
        )}

        <div className="flex items-center gap-2 mt-0.5">
          <StatusBadge status={item.status} />
          {asAudio?.duration && (
            <span className="inline-flex items-center gap-1 text-micro text-text-tertiary tabular-nums">
              <Clock size={10} />
              {asAudio.duration}
            </span>
          )}
        </div>
      </div>
    </button>
  );
};

export default MediaCard;
