import React from 'react';
import { clsx } from 'clsx';
import type { Download } from '../../hooks/useDownloads';

/**
 * Shared formatting + presentation primitives for the Activity tables.
 *
 * Mirrors the real backend `DownloadResponse` shape:
 *   size_bytes · download_speed (bytes/sec) · eta_seconds · progress (0-100 float)
 * Em-dash fallback shows only when the backend genuinely has nothing yet.
 *
 * Visual style is the functional theme: dot+label status (no pill chips), a
 * quiet media tag, and a calm progress bar. Semantic colors live in the dot.
 */

type DownloadStatus = Download['status'];

const STATUS_META: Record<DownloadStatus, { label: string; dot: string; spin?: boolean }> = {
  queued: { label: 'Queued', dot: 'bg-text-tertiary' },
  downloading: { label: 'Downloading', dot: 'bg-accent-orange', spin: true },
  importing: { label: 'Importing', dot: 'bg-accent', spin: true },
  completed: { label: 'Completed', dot: 'bg-accent-green' },
  imported: { label: 'Imported', dot: 'bg-accent-green' },
  failed: { label: 'Failed', dot: 'bg-accent-red' },
  removed: { label: 'Removed', dot: 'bg-text-tertiary' },
};

/** Dot + label status, semantic color. Consistent with the shared StatusBadge. */
export const DownloadStatusBadge: React.FC<{ status: DownloadStatus; className?: string }> = ({
  status,
  className,
}) => {
  const meta = STATUS_META[status] ?? STATUS_META.queued;
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary whitespace-nowrap',
        className,
      )}
    >
      <span className={clsx('w-1.5 h-1.5 rounded-full flex-shrink-0', meta.dot, meta.spin && 'pulse-dot')} />
      {meta.label}
    </span>
  );
};

/**
 * Inline progress bar + percentage. `queued` with no progress renders a quiet
 * track so the column never looks like a stalled 0%.
 */
export const ProgressBar: React.FC<{
  progress: number | null | undefined;
  status: DownloadStatus;
}> = ({ progress, status }) => {
  const pct = Math.max(0, Math.min(100, progress ?? 0));
  const isActive = status === 'downloading' || status === 'importing';
  const barColor = status === 'importing' ? 'bg-accent' : 'bg-accent-orange';

  if (status === 'queued' && pct === 0) {
    return (
      <div className="flex items-center gap-2 min-w-0">
        <div className="h-1 flex-1 rounded-full bg-bg-elevated overflow-hidden" />
        <span className="text-micro text-text-tertiary tabular-nums w-8 text-right">—</span>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-2 min-w-0">
      <div className="h-1 flex-1 rounded-full bg-bg-elevated overflow-hidden">
        <div
          className={clsx('h-full rounded-full transition-[width] duration-500', isActive ? barColor : 'bg-accent-green')}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span
        className={clsx(
          'text-micro tabular-nums w-8 text-right',
          isActive ? 'text-text-secondary' : 'text-text-tertiary',
        )}
      >
        {pct.toFixed(0)}%
      </span>
    </div>
  );
};

/** Quiet media-type tag (book vs audiobook) for the title cell. */
export const TypePill: React.FC<{ type: Download['type'] }> = ({ type }) => (
  <span
    className={clsx(
      'flex-shrink-0 text-micro font-medium px-1.5 py-0.5 rounded border',
      type === 'audiobook'
        ? 'text-audio border-audio/30 bg-audio/5'
        : 'text-text-secondary border-border-strong bg-bg-tertiary',
    )}
  >
    {type === 'audiobook' ? 'Audio' : 'Book'}
  </span>
);
