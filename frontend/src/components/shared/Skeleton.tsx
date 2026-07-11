import React from 'react';
import { clsx } from 'clsx';

interface SkeletonProps {
  className?: string;
  style?: React.CSSProperties;
}

export const Skeleton: React.FC<SkeletonProps> = ({ className, style }) => {
  return (
    <div
      className={clsx('rounded shimmer', className)}
      style={style}
      aria-hidden="true"
    />
  );
};

export default Skeleton;
