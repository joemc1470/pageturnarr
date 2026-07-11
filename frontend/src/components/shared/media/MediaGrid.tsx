import React from 'react';
import { BookOpen, Headphones } from 'lucide-react';
import { MediaCard } from './MediaCard';
import { Skeleton } from '../Skeleton';
import { MEDIA, type MediaItem, type MediaKind } from './media';

interface MediaGridProps {
  items: MediaItem[];
  media: MediaKind;
  isLoading?: boolean;
  onItemClick?: (item: MediaItem) => void;
  emptyMessage?: string;
}

// Dense grid of small covers (matches the Library grid) — never a poster wall.
const GRID_CLASS =
  'grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8 gap-1';

/** Responsive cover grid, parameterized over book | audio. */
export const MediaGrid: React.FC<MediaGridProps> = ({
  items,
  media,
  isLoading = false,
  onItemClick,
  emptyMessage,
}) => {
  const cfg = MEDIA[media];
  const EmptyIcon = media === 'audio' ? Headphones : BookOpen;

  if (isLoading) {
    return (
      <div className="flex-1 overflow-y-auto px-6 py-4">
        <div className={GRID_CLASS}>
          {Array.from({ length: 24 }).map((_, i) => (
            <div key={i} className="flex flex-col gap-2 p-2">
              <Skeleton className="w-full rounded-md" style={{ aspectRatio: '2 / 3' }} />
              <Skeleton className="h-3.5 w-3/4" />
              <Skeleton className="h-3 w-1/2" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (!items.length) {
    return (
      <div className="flex-1 flex items-center justify-center text-center px-6 py-24">
        <div className="flex flex-col items-center gap-3">
          <EmptyIcon size={36} className="text-text-tertiary opacity-40" />
          <p className="text-sm text-text-secondary">
            {emptyMessage ?? `No ${cfg.noun} found.`}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto px-6 py-4">
      <div className={GRID_CLASS}>
        {items.map((item) => (
          <MediaCard key={item.id} item={item} media={media} onClick={onItemClick} />
        ))}
      </div>
    </div>
  );
};

export default MediaGrid;
