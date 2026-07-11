import React from 'react';
import { clsx } from 'clsx';
import type { CalendarFileStatus, CalendarMedia } from '../../hooks/useCalendar';

/**
 * Calendar presentation chips — same dot+label / quiet-tag language as the
 * Activity tables (see downloadFormat.tsx), kept restrained per DESIGN.md.
 */

/**
 * "Do I have this release?" — the defining Readarr calendar signal.
 *   has-file → emerald "Have" · missing → red "Missing".
 * Dot carries the meaning; the neutral label stays readable.
 */
export const FileStatusBadge: React.FC<{
  status: CalendarFileStatus;
  className?: string;
}> = ({ status, className }) => {
  const have = status === 'has-file';
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary whitespace-nowrap',
        className,
      )}
    >
      <span
        className={clsx(
          'w-1.5 h-1.5 rounded-full flex-shrink-0',
          have ? 'bg-accent-green' : 'bg-accent-red',
        )}
      />
      {have ? 'Have' : 'Missing'}
    </span>
  );
};

/** Quiet media-type tag (book vs audiobook). Violet tint for audio, neutral for book. */
export const MediaTag: React.FC<{ media: CalendarMedia }> = ({ media }) => (
  <span
    className={clsx(
      'flex-shrink-0 text-micro font-medium px-1.5 py-0.5 rounded border',
      media === 'audiobook'
        ? 'text-audio border-audio/30 bg-audio/5'
        : 'text-text-secondary border-border-strong bg-bg-tertiary',
    )}
  >
    {media === 'audiobook' ? 'Audio' : 'Book'}
  </span>
);
