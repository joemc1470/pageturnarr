import React from 'react';
import { clsx } from 'clsx';

type Status = 'imported' | 'wanted' | 'downloading' | 'missing';

interface StatusBadgeProps {
  status: Status;
  className?: string;
}

/**
 * Status badge — small colored dot + label, semantic color (per DESIGN.md).
 * Restrained: a neutral chip carries the label; the dot carries the meaning.
 * Consistent everywhere a library item shows state.
 */
const config: Record<Status, { label: string; dot: string }> = {
  imported: { label: 'Imported', dot: 'bg-accent-green' },
  wanted: { label: 'Wanted', dot: 'bg-text-tertiary' },
  downloading: { label: 'Downloading', dot: 'bg-accent-orange' },
  missing: { label: 'Missing', dot: 'bg-accent-red' },
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, className }) => {
  const { label, dot } = config[status] ?? config.missing;

  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary whitespace-nowrap',
        className
      )}
    >
      <span
        className={clsx(
          'w-1.5 h-1.5 rounded-full flex-shrink-0',
          dot,
          status === 'downloading' && 'pulse-dot'
        )}
      />
      {label}
    </span>
  );
};

export default StatusBadge;
