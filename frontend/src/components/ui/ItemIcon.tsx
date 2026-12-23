import { useEffect, useState } from 'react';
import { buildProxyIconUrl, resolveIconUrl } from '@/ipc/commands';

export interface ItemIconProps {
  src?: string | null;
  alt: string;
  fallbackLabel?: string;
  className?: string;
  fallbackClassName?: string;
  loading?: 'lazy' | 'eager';
}

/**
 * Resilient PoE2 item icon with:
 * 1. Normalized CDN HTTPS URL + `referrerPolicy="no-referrer"`
 * 2. Automatic fallback to the Rust disk-cached `poe-icon://` / `http://poe-icon.localhost/remote` proxy
 * 3. Crisp styled monogram fallback so OS broken-image placeholders never appear
 */
export function ItemIcon({
  src,
  alt,
  fallbackLabel,
  className = 'w-6 h-6 object-contain shrink-0',
  fallbackClassName,
  loading = 'lazy',
}: ItemIconProps) {
  const resolved = resolveIconUrl(src ?? '');
  const proxyUrl = buildProxyIconUrl(resolved);
  const [stage, setStage] = useState<0 | 1 | 2>(0);

  useEffect(() => {
    setStage(0);
  }, [resolved]);

  if (!resolved || stage === 2) {
    const label = (fallbackLabel || alt || '?').trim().slice(0, 1).toUpperCase() || '?';
    return (
      <div
        aria-hidden="true"
        className={
          fallbackClassName ??
          `${className} rounded bg-bg-mode border border-border-subtle flex items-center justify-center text-[10px] font-bold text-gold-mid select-none`
        }
      >
        {label}
      </div>
    );
  }

  const activeSrc = stage === 1 && proxyUrl ? proxyUrl : resolved;

  return (
    <img
      src={activeSrc}
      alt={alt}
      loading={loading}
      referrerPolicy="no-referrer"
      className={className}
      onError={() => {
        if (stage === 0 && proxyUrl) {
          setStage(1);
        } else {
          setStage(2);
        }
      }}
    />
  );
}
