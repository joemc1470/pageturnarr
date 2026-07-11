import React from 'react';
import { clsx } from 'clsx';

type Tone = 'ok' | 'off' | 'unknown' | 'warn';

interface StatusDotProps {
  tone: Tone;
  children: React.ReactNode;
  className?: string;
}

/**
 * Read-only state indicator for Settings — a small semantic dot + label.
 *
 * Mirrors the shared StatusBadge grammar (gap-1.5, 1.5px dot, calm neutral
 * label) but carries config/automation states (on/off/unknown/warn) instead of
 * the media library's imported/wanted/etc. The dot carries the meaning; the
 * label stays neutral text. No pill background — matches the reference screens.
 */
const dotColor: Record<Tone, string> = {
  ok: 'bg-accent-green',
  off: 'bg-text-tertiary',
  unknown: 'bg-text-tertiary',
  warn: 'bg-accent-orange',
};

export const StatusDot: React.FC<StatusDotProps> = ({ tone, children, className }) => (
  <span
    className={clsx(
      'inline-flex items-center gap-1.5 text-sm font-medium text-text-secondary whitespace-nowrap',
      className
    )}
  >
    <span className={clsx('w-1.5 h-1.5 rounded-full flex-shrink-0', dotColor[tone])} />
    {children}
  </span>
);

/**
 * Boolean status from an env-driven flag. `undefined` => the backend didn't
 * report the value, so we say "Unknown" rather than guessing on/off.
 */
export const BoolStatus: React.FC<{
  value: boolean | undefined;
  onLabel?: string;
  offLabel?: string;
}> = ({ value, onLabel = 'On', offLabel = 'Off' }) => {
  if (value === undefined) return <StatusDot tone="unknown">Unknown</StatusDot>;
  return value ? (
    <StatusDot tone="ok">{onLabel}</StatusDot>
  ) : (
    <StatusDot tone="off">{offLabel}</StatusDot>
  );
};

export default StatusDot;
