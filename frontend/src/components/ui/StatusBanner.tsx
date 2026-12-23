import type { ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react';
import { RichText } from '@/i18n/RichText';

export type StatusBannerKind = 'info' | 'success' | 'warning' | 'error';

export interface StatusBannerProps {
  kind?: StatusBannerKind;
  title?: string;
  message?: string;
  rich?: boolean;
  children?: ReactNode;
  actionLabel?: string;
  onAction?: () => void;
  onDismiss?: () => void;
  className?: string;
}

const BANNER_STYLES: Record<StatusBannerKind, { container: string; icon: typeof Info }> = {
  info: {
    container: 'bg-status-info-bg border-status-info text-status-info-text',
    icon: Info,
  },
  success: {
    container: 'bg-status-success-bg border-status-success-border text-status-success-text',
    icon: CheckCircle2,
  },
  warning: {
    container: 'bg-status-warning-bg border-status-warning-border text-status-warning-text',
    icon: AlertTriangle,
  },
  error: {
    container: 'bg-status-error-bg border-status-error-border text-status-error-text',
    icon: XCircle,
  },
};

/** Inline status banner with info/success/warning/error variants, safe RichText support, and optional action/dismiss. */
export function StatusBanner({
  kind = 'info',
  title,
  message,
  rich = false,
  children,
  actionLabel,
  onAction,
  onDismiss,
  className = '',
}: StatusBannerProps) {
  const { container, icon: Icon } = BANNER_STYLES[kind];

  return (
    <div
      role={kind === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 px-3 py-2 rounded-md border text-xs leading-relaxed ${container} ${className}`.trim()}
    >
      <Icon size={14} className="shrink-0 mt-0.5" strokeWidth={2.2} />
      <div className="flex-1 min-w-0">
        {title ? <div className="font-bold text-[11px] mb-0.5">{title}</div> : null}
        {message !== undefined ? (
          <div className="break-words">{rich ? <RichText text={message} /> : message}</div>
        ) : null}
        {children}
      </div>
      {actionLabel && onAction ? (
        <button
          type="button"
          onClick={onAction}
          className="shrink-0 px-2 py-0.5 rounded border border-current/40 bg-black/20 hover:bg-black/35 text-[11px] font-semibold cursor-pointer transition-colors"
        >
          {actionLabel}
        </button>
      ) : null}
      {onDismiss ? (
        <button
          type="button"
          aria-label="Dismiss"
          onClick={onDismiss}
          className="shrink-0 p-0.5 rounded opacity-75 hover:opacity-100 hover:bg-black/20 cursor-pointer transition-colors"
        >
          <X size={13} strokeWidth={2.2} />
        </button>
      ) : null}
    </div>
  );
}
