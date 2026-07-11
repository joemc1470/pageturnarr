import React from 'react';
import { clsx } from 'clsx';

interface PageHeaderProps {
  /** Primary heading — rendered at the `page-title` type role. */
  title: React.ReactNode;
  /** Optional supporting line beneath the title. */
  subtitle?: React.ReactNode;
  /** Right-aligned actions slot (buttons, toggles, badges). */
  actions?: React.ReactNode;
  /** Optional node rendered to the left of the title (back button, avatar). */
  leading?: React.ReactNode;
  className?: string;
}

/**
 * In-content page / section header. Establishes one consistent title treatment
 * so pages stop hand-rolling their own <h1> sizes.
 *
 * This is NOT the sticky TopBar (that lives in layout/TopBar and owns search +
 * view-mode toggles). Use PageHeader for detail views and section intros that
 * scroll with the content.
 */
export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  subtitle,
  actions,
  leading,
  className,
}) => {
  return (
    <div className={clsx('flex items-start justify-between gap-4', className)}>
      <div className="flex items-start gap-3 min-w-0">
        {leading && <div className="flex-shrink-0">{leading}</div>}
        <div className="flex flex-col gap-1 min-w-0">
          <h1 className="text-page-title font-semibold text-text-primary leading-tight tracking-tight">
            {title}
          </h1>
          {subtitle && (
            <p className="text-sm text-text-secondary leading-snug">{subtitle}</p>
          )}
        </div>
      </div>
      {actions && (
        <div className="flex items-center gap-2 flex-shrink-0">{actions}</div>
      )}
    </div>
  );
};

export default PageHeader;
