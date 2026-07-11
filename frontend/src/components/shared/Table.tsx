import React from 'react';
import { clsx } from 'clsx';

/**
 * Restrained table primitive (DESIGN.md "real tables/lists").
 *
 * A CSS-grid table: one `template` string keeps the header row and every body
 * row column-aligned. Panel container (bg-secondary + hairline border), a
 * micro-label uppercase header, comfortable row height, subtle `bg-white/[0.02]`
 * hover, thin `border-b` between rows. No zebra striping, no heavy chrome.
 *
 * Usage:
 *   <Table.Root>
 *     <Table.Header template={GRID}>
 *       <Table.HeaderCell>Title</Table.HeaderCell> …
 *     </Table.Header>
 *     <Table.Row template={GRID} onClick={…}>
 *       <Table.Cell>…</Table.Cell> …
 *     </Table.Row>
 *   </Table.Root>
 */

const Root: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className,
}) => (
  <div
    className={clsx(
      'rounded-lg border border-border bg-bg-secondary overflow-hidden',
      className
    )}
  >
    {children}
  </div>
);

const Header: React.FC<{
  template: string;
  children: React.ReactNode;
  className?: string;
}> = ({ template, children, className }) => (
  <div
    className={clsx(
      'grid items-center gap-3 px-4 py-2 border-b border-border',
      'text-micro font-semibold uppercase tracking-wide text-text-tertiary',
      className
    )}
    style={{ gridTemplateColumns: template }}
  >
    {children}
  </div>
);

const HeaderCell: React.FC<{
  children?: React.ReactNode;
  align?: 'left' | 'right' | 'center';
  className?: string;
}> = ({ children, align = 'left', className }) => (
  <span
    className={clsx(
      align === 'right' && 'text-right',
      align === 'center' && 'text-center',
      'truncate',
      className
    )}
  >
    {children}
  </span>
);

const Row: React.FC<{
  template: string;
  children: React.ReactNode;
  onClick?: () => void;
  muted?: boolean;
  busy?: boolean;
  className?: string;
}> = ({ template, children, onClick, muted, busy, className }) => (
  <div
    onClick={onClick}
    className={clsx(
      'grid items-center gap-3 px-4 h-14 border-b border-border last:border-b-0',
      'transition-colors duration-150',
      onClick && 'cursor-pointer',
      'hover:bg-white/[0.02]',
      muted && 'opacity-55',
      busy && 'opacity-50 pointer-events-none',
      className
    )}
    style={{ gridTemplateColumns: template }}
  >
    {children}
  </div>
);

const Cell: React.FC<{
  children?: React.ReactNode;
  align?: 'left' | 'right' | 'center';
  className?: string;
}> = ({ children, align = 'left', className }) => (
  <div
    className={clsx(
      'min-w-0',
      align === 'right' && 'text-right',
      align === 'center' && 'text-center',
      className
    )}
  >
    {children}
  </div>
);

// This namespace-style export is intentionally kept for the table compound-component API.
// eslint-disable-next-line react-refresh/only-export-components
export const Table = { Root, Header, HeaderCell, Row, Cell };
export default Table;
