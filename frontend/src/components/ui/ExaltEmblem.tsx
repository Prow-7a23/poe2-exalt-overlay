import { useId } from 'react';

export interface ExaltEmblemProps {
  size?: number;
  className?: string;
}

/** Shared PoE2 Exalt diamond medallion SVG emblem with unique gradient IDs. */
export function ExaltEmblem({ size = 28, className = '' }: ExaltEmblemProps) {
  const uid = useId();
  const medallionId = `exalt-medallion-${uid}`;
  const diamondId = `exalt-diamond-${uid}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className={`shrink-0 ${className}`.trim()}
    >
      <defs>
        <linearGradient id={medallionId} x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#1E2331" />
          <stop offset="100%" stopColor="#0C0E14" />
        </linearGradient>
        <linearGradient id={diamondId} x1="14" y1="14" x2="50" y2="50" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FFE394" />
          <stop offset="55%" stopColor="#E6B84C" />
          <stop offset="100%" stopColor="#9C7221" />
        </linearGradient>
      </defs>
      <circle cx="32" cy="32" r="27" fill={`url(#${medallionId})`} stroke="#E6B84C" strokeWidth="3.2" />
      <polygon
        points="32,14 47.8,32 32,50 16.2,32"
        fill={`url(#${diamondId})`}
        stroke="#FFF0BF"
        strokeWidth="1.3"
      />
      <circle cx="32" cy="32" r="5" fill="#141822" />
    </svg>
  );
}
