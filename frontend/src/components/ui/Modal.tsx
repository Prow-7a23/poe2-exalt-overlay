import { useEffect, useId, type MouseEvent, type ReactNode } from 'react';
import { X } from 'lucide-react';

export type ModalSize = 'sm' | 'md' | 'lg' | 'xl';

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  icon?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  size?: ModalSize;
  closeOnBackdrop?: boolean;
  id?: string;
  className?: string;
}

const SIZE_CLASSES: Record<ModalSize, string> = {
  sm: 'max-w-md',
  md: 'max-w-lg',
  lg: 'max-w-2xl',
  xl: 'max-w-4xl',
};

/** Accessible obsidian backdrop modal with ESC close, scrollable body, and footer slot. */
export function Modal({
  open,
  onClose,
  title,
  subtitle,
  icon,
  children,
  footer,
  size = 'md',
  closeOnBackdrop = true,
  id,
  className = '',
}: ModalProps) {
  const titleId = useId();

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleBackdropClick = (e: MouseEvent<HTMLDivElement>) => {
    if (closeOnBackdrop && e.target === e.currentTarget) {
      onClose();
    }
  };

  return (
    <div
      id={id}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={handleBackdropClick}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-[2px]"
    >
      <div
        className={`w-full ${SIZE_CLASSES[size]} max-h-[88vh] flex flex-col rounded-lg border border-border-gold bg-bg-overlay shadow-2xl overflow-hidden ${className}`.trim()}
      >
        <header className="shrink-0 flex items-start justify-between gap-3 px-4 py-3 bg-bg-header border-b border-border-gold-dim">
          <div className="flex items-center gap-2.5 min-w-0">
            {icon ? <span className="text-gold-bright shrink-0">{icon}</span> : null}
            <div className="min-w-0">
              <h2 id={titleId} className="text-sm font-bold text-gold-bright truncate">
                {title}
              </h2>
              {subtitle ? <p className="text-[11px] text-text-muted truncate">{subtitle}</p> : null}
            </div>
          </div>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="shrink-0 p-1 rounded border border-transparent text-text-muted hover:text-text-primary hover:bg-bg-elevated hover:border-border-hover cursor-pointer transition-colors"
          >
            <X size={15} strokeWidth={2.2} />
          </button>
        </header>

        <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3.5 text-xs text-text-primary">
          {children}
        </div>

        {footer ? (
          <footer className="shrink-0 flex items-center justify-end gap-2 px-4 py-2.5 bg-bg-base border-t border-border-subtle">
            {footer}
          </footer>
        ) : null}
      </div>
    </div>
  );
}
