import React from 'react';
import { Search } from 'lucide-react';
import { clsx } from 'clsx';
import { ViewToggle, type ViewMode } from '../shared/ViewToggle';

interface TopBarProps {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  onSearch?: (value: string) => void;
  searchValue?: string;
  viewMode?: ViewMode;
  onViewModeChange?: (mode: ViewMode) => void;
  actions?: React.ReactNode;
}

/**
 * One shared, sticky page header (per DESIGN.md): page title (left) + search +
 * actions (right). Solid surface, hairline bottom border — no blur/translucency.
 */
export const TopBar: React.FC<TopBarProps> = ({
  title,
  subtitle,
  onSearch,
  searchValue,
  viewMode,
  onViewModeChange,
  actions,
}) => {
  return (
    <header className="flex items-center gap-4 h-14 px-5 flex-shrink-0 border-b border-border bg-bg-primary">
      {/* Title */}
      <div className="flex flex-col min-w-0 flex-shrink-0">
        <h1 className="text-page-title font-semibold text-text-primary leading-tight tracking-tight truncate">
          {title}
        </h1>
        {subtitle && (
          <p className="text-xs text-text-tertiary leading-tight truncate tabular-nums">{subtitle}</p>
        )}
      </div>

      {/* Spacer */}
      <div className="flex-1" />

      {/* Search */}
      {onSearch !== undefined && (
        <div className="relative flex items-center flex-shrink-0">
          <Search
            size={14}
            className="absolute left-2.5 text-text-tertiary pointer-events-none"
          />
          <input
            type="text"
            placeholder="Search…"
            value={searchValue ?? ''}
            onChange={(e) => onSearch(e.target.value)}
            className={clsx(
              'w-56 pl-8 pr-3 h-8 rounded-md text-sm',
              'bg-bg-tertiary border border-border',
              'text-text-primary placeholder-text-tertiary',
              'focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent',
              'transition-colors duration-150'
            )}
          />
        </div>
      )}

      {/* View mode toggle (legacy slot; most pages pass this via `actions`) */}
      {viewMode !== undefined && onViewModeChange && (
        <ViewToggle value={viewMode} onChange={onViewModeChange} />
      )}

      {/* Custom actions */}
      {actions && <div className="flex items-center gap-2 flex-shrink-0">{actions}</div>}
    </header>
  );
};

export default TopBar;
