import React from 'react';
import { clsx } from 'clsx';

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  icon?: React.ReactNode;
  className?: string;
}

export const Input: React.FC<InputProps> = ({
  label,
  icon,
  className,
  id,
  ...props
}) => {
  const inputId = id ?? (label ? label.toLowerCase().replace(/\s+/g, '-') : undefined);

  return (
    <div className={clsx('flex flex-col gap-1.5', className)}>
      {label && (
        <label
          htmlFor={inputId}
          className="text-micro font-medium uppercase tracking-wide text-text-tertiary"
        >
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        {icon && (
          <span className="absolute left-2.5 text-text-tertiary pointer-events-none flex items-center">
            {icon}
          </span>
        )}
        <input
          id={inputId}
          {...props}
          className={clsx(
            'w-full bg-bg-tertiary text-text-primary rounded-md',
            'border border-border placeholder-text-tertiary',
            'text-sm h-9 transition-colors duration-150',
            'focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent',
            'disabled:opacity-40 disabled:cursor-not-allowed',
            icon ? 'pl-8 pr-3' : 'px-3'
          )}
        />
      </div>
    </div>
  );
};

export default Input;
