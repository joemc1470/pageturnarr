import React from 'react';
import { clsx } from 'clsx';
import { BookOpen, Headphones, User } from 'lucide-react';

type CoverKind = 'book' | 'audio' | 'author';

interface CoverProps {
  src?: string | null;
  alt: string;
  kind?: CoverKind;
  /** Small list thumbnail (40×56) by default; `grid` is the larger grid tile. */
  size?: 'thumb' | 'grid';
  className?: string;
}

/**
 * Small, neutral cover thumbnail — the functional theme's answer to poster
 * walls. Default 40×56 (5:7) for list rows; `grid` fills its tile at a 2:3
 * book ratio. Placeholder is a flat zinc panel with a quiet glyph — no
 * decorative gradients.
 */
export const Cover: React.FC<CoverProps> = ({
  src,
  alt,
  kind = 'book',
  size = 'thumb',
  className,
}) => {
  const Glyph = kind === 'author' ? User : kind === 'audio' ? Headphones : BookOpen;
  const glyphSize = size === 'thumb' ? 14 : 22;

  const box =
    size === 'thumb'
      ? 'w-10 h-14 rounded-[3px]'
      : 'w-full rounded-md';

  return (
    <div
      className={clsx(
        'relative flex-shrink-0 overflow-hidden bg-bg-tertiary border border-border',
        box,
        className
      )}
      style={size === 'grid' ? { aspectRatio: '2 / 3' } : undefined}
    >
      {src ? (
        <img
          src={src}
          alt={alt}
          className="absolute inset-0 w-full h-full object-cover"
          loading="lazy"
        />
      ) : (
        <div className="absolute inset-0 flex items-center justify-center">
          <Glyph size={glyphSize} className="text-text-tertiary opacity-60" />
        </div>
      )}
    </div>
  );
};

export default Cover;
