import React from 'react';
import { clsx } from 'clsx';

export type Protocol = 'usenet' | 'torrent';

/**
 * Quiet release-protocol tag, same visual grammar as the media TypePill
 * (small border pill, no saturated fill). Renders nothing when `protocol`
 * is absent — older payloads without the field show no badge rather than
 * a guessed one. Seeders (torrent-only) render separately at the call site
 * alongside the other stat fields (size, grabs, etc.).
 */
export const ProtocolBadge: React.FC<{
  protocol?: Protocol;
  className?: string;
}> = ({ protocol, className }) => {
  if (!protocol) return null;
  return (
    <span
      className={clsx(
        'flex-shrink-0 text-micro font-medium px-1.5 py-0.5 rounded border text-text-secondary border-border-strong bg-bg-tertiary',
        className,
      )}
    >
      {protocol === 'torrent' ? 'TORRENT' : 'USENET'}
    </span>
  );
};

export default ProtocolBadge;
