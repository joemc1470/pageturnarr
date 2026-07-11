import React from 'react';
import { Loader2 } from 'lucide-react';
import { clsx } from 'clsx';

// Functional variants (primary/secondary/destructive) + per-media accent
// variants (book/audio/author). The media variants exist so pages stop
// hand-overriding className with inline bg-[var(--accent-purple)] etc.
//
// Restyle (functional theme): rounded-md (NOT pills), filled-accent primary,
// ghost/outline secondary, red-ghost destructive. Calm 150ms color transition,
// no scale/spring. In the neutral theme book + author share the blue accent;
// audio keeps its violet tint.
type Variant = 'primary' | 'secondary' | 'destructive' | 'book' | 'audio' | 'author';
type Size = 'sm' | 'md' | 'lg';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  icon?: React.ReactNode;
  loading?: boolean;
  children?: React.ReactNode;
  className?: string;
}

const variantClasses: Record<Variant, string> = {
  primary:
    'bg-accent text-white border border-transparent hover:bg-accent-hover active:bg-accent-hover',
  secondary:
    'bg-transparent border border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated active:bg-bg-tertiary',
  destructive:
    'bg-transparent border border-transparent text-accent-red hover:bg-accent-red/10 active:bg-accent-red/15',
  // Media-typed: blue=book/author, violet=audio. Filled, calm.
  book: 'bg-accent text-white border border-transparent hover:bg-accent-hover active:bg-accent-hover',
  audio:
    'bg-accent-purple text-white border border-transparent hover:brightness-110 active:brightness-95',
  author: 'bg-accent text-white border border-transparent hover:bg-accent-hover active:bg-accent-hover',
};

const sizeClasses: Record<Size, string> = {
  sm: 'h-7 px-2.5 text-xs gap-1.5',
  md: 'h-8 px-3 text-sm gap-1.5',
  lg: 'h-10 px-4 text-sm gap-2',
};

export const Button: React.FC<ButtonProps> = ({
  variant = 'secondary',
  size = 'md',
  icon,
  loading = false,
  children,
  className,
  disabled,
  ...props
}) => {
  return (
    <button
      {...props}
      disabled={disabled || loading}
      className={clsx(
        'inline-flex items-center justify-center font-medium rounded-md transition-colors duration-150 whitespace-nowrap',
        'disabled:opacity-40 disabled:cursor-not-allowed',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1 focus-visible:ring-offset-bg-primary',
        variantClasses[variant],
        sizeClasses[size],
        className
      )}
    >
      {loading ? (
        <Loader2
          size={size === 'sm' ? 13 : size === 'lg' ? 16 : 14}
          className="animate-spin flex-shrink-0"
        />
      ) : icon ? (
        <span className="flex-shrink-0">{icon}</span>
      ) : null}
      {children}
    </button>
  );
};

export default Button;
