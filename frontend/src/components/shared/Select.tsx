import React from 'react';
import { clsx } from 'clsx';
import { ChevronDown } from 'lucide-react';

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  className?: string;
  children: React.ReactNode;
}

/**
 * Token-styled native <select>. Matches Input's surface (bg-tertiary, border,
 * focus ring, rounded-md) with a chevron affordance.
 */
export const Select: React.FC<SelectProps> = ({ label, className, id, children, ...props }) => {
  const selectId = id ?? (label ? label.toLowerCase().replace(/\s+/g, '-') : undefined);
  return (
    <div className={clsx('flex flex-col gap-1.5', className)}>
      {label && (
        <label
          htmlFor={selectId}
          className="text-micro font-medium uppercase tracking-wide text-text-tertiary"
        >
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        <select
          id={selectId}
          {...props}
          className={clsx(
            'w-full appearance-none bg-bg-tertiary text-text-primary rounded-md',
            'border border-border text-sm h-9 transition-colors duration-150',
            'focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent',
            'disabled:opacity-40 disabled:cursor-not-allowed',
            'pl-3 pr-8 cursor-pointer'
          )}
        >
          {children}
        </select>
        <ChevronDown
          size={14}
          className="absolute right-2.5 text-text-tertiary pointer-events-none"
        />
      </div>
    </div>
  );
};

export default Select;
