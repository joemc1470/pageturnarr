import React from 'react';
import { LayoutGrid, List } from 'lucide-react';
import { clsx } from 'clsx';

export type ViewMode = 'grid' | 'list';

interface ViewToggleProps {
  value: ViewMode;
  onChange: (mode: ViewMode) => void;
  className?: string;
}

/**
 * Grid ↔ list segmented control. Restrained: a bordered group of two square
 * buttons, the active one filled with the bg-elevated surface (not the accent —
 * the accent is reserved for primary actions). 150ms color transition only.
 */
export const ViewToggle: React.FC<ViewToggleProps> = ({ value, onChange, className }) => {
  const btn = (mode: ViewMode, label: string, Icon: typeof LayoutGrid) => (
    <button
      type="button"
      onClick={() => onChange(mode)}
      aria-pressed={value === mode}
      title={label}
      className={clsx(
        'flex items-center justify-center w-7 h-7 transition-colors duration-150',
        value === mode
          ? 'bg-bg-elevated text-text-primary'
          : 'text-text-tertiary hover:text-text-secondary'
      )}
    >
      <Icon size={15} />
    </button>
  );

  return (
    <div
      className={clsx(
        'inline-flex items-center rounded-md border border-border-strong overflow-hidden',
        className
      )}
    >
      {btn('grid', 'Grid view', LayoutGrid)}
      <span className="w-px self-stretch bg-border-strong" />
      {btn('list', 'List view', List)}
    </div>
  );
};

export default ViewToggle;
