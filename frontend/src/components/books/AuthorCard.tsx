import React from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { clsx } from 'clsx';
import { Cover } from '../shared/Cover';
import type { Author } from '../../hooks/useBooks';

export interface AuthorStats {
  total: number;
  imported: number;
  wanted: number;
  downloading: number;
  audiobooks: number;
  audiobooksImported: number;
  audiobooksWanted: number;
}

interface AuthorCardProps {
  author: Author;
  stats: AuthorStats;
  imageUrl?: string;
  monitored?: boolean;
  onClick?: () => void;
}

/** Small "monitored / off" eye marker — used by both card and row. */
const MonitorMark: React.FC<{ monitored?: boolean }> = ({ monitored }) => {
  if (monitored === undefined) return null;
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1 text-micro font-medium',
        monitored ? 'text-text-secondary' : 'text-text-tertiary'
      )}
      title={monitored ? 'Monitored' : 'Not monitored'}
    >
      {monitored ? <Eye size={11} /> : <EyeOff size={11} />}
    </span>
  );
};

/** Counts line: imported/total (+ audio), and a wanted callout when > 0. */
const CountSummary: React.FC<{ stats: AuthorStats; className?: string }> = ({
  stats,
  className,
}) => {
  const totalAll = stats.total + stats.audiobooks;
  const importedAll = stats.imported + stats.audiobooksImported;
  const wantedAll = stats.wanted + stats.audiobooksWanted;

  return (
    <div className={clsx('flex items-center gap-2 text-xs tabular-nums', className)}>
      {totalAll > 0 ? (
        <span className="text-text-tertiary">
          <span className="text-text-secondary">{importedAll}</span>/{totalAll}
        </span>
      ) : (
        <span className="text-text-tertiary">No titles</span>
      )}
      {wantedAll > 0 && (
        <span className="text-accent font-medium">{wantedAll} wanted</span>
      )}
    </div>
  );
};

/**
 * Author tile for the Library grid — a small cover, name, and a calm count
 * summary. No gradients, no spring, no overlay chrome. Hover just lifts the
 * border + surface. The "wanted" count is the one bit of accent so the
 * actionable state pops at a glance.
 */
export const AuthorCard: React.FC<AuthorCardProps> = ({
  author,
  stats,
  imageUrl,
  monitored,
  onClick,
}) => {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group flex flex-col gap-2 text-left rounded-md p-2 border border-transparent hover:border-border hover:bg-bg-secondary transition-colors duration-150"
    >
      <Cover src={imageUrl} alt={author.name} kind="author" size="grid" />
      <div className="flex flex-col gap-0.5 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <p className="flex-1 text-card-title font-medium text-text-primary truncate leading-snug">
            {author.name}
          </p>
          <MonitorMark monitored={monitored} />
        </div>
        <CountSummary stats={stats} />
      </div>
    </button>
  );
};

type AuthorRowProps = AuthorCardProps;

/**
 * Compact list-row variant of an author for the Library list view. Same data,
 * denser: thumbnail + name + monitor mark on the left, counts on the right.
 */
export const AuthorRow: React.FC<AuthorRowProps> = ({
  author,
  stats,
  imageUrl,
  monitored,
  onClick,
}) => {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group w-full flex items-center gap-3 px-3 h-16 text-left border-b border-border last:border-b-0 hover:bg-white/[0.02] transition-colors duration-150"
    >
      <Cover src={imageUrl} alt={author.name} kind="author" size="thumb" />
      <div className="flex items-center gap-2 min-w-0 flex-1">
        <p className="text-card-title font-medium text-text-primary truncate">{author.name}</p>
        <MonitorMark monitored={monitored} />
      </div>
      <CountSummary stats={stats} className="flex-shrink-0 justify-end" />
    </button>
  );
};

export default AuthorCard;
