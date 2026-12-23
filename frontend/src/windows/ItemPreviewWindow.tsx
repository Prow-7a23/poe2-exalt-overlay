import { useCallback, useEffect, useLayoutEffect, useRef } from 'react';
import { Eye } from 'lucide-react';
import { ItemTooltipCard } from '@/components/ui';
import { t } from '@/i18n';
import { getLastItemPreview, isTauriRuntime, resizeWindow } from '@/ipc/commands';
import { listenEvent } from '@/ipc/events';
import { useAppStore } from '@/store/appStore';
import { formatListingPrice } from './windowHelpers';

export function ItemPreviewWindow() {
  const itemPreview = useAppStore((s) => s.itemPreview);
  const setItemPreview = useAppStore((s) => s.setItemPreview);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const lastSizeRef = useRef<{ w: number; h: number }>({ w: 0, h: 0 });

  useEffect(() => {
    document.documentElement.classList.add('overlay-transparent');
    document.body.classList.add('overlay-transparent');

    let active = true;
    void getLastItemPreview()
      .then((cached) => {
        if (active && cached) setItemPreview(cached);
      })
      .catch(() => undefined);

    let unlisten: (() => void) | null = null;
    void listenEvent('item-preview-update', (payload) => {
      setItemPreview(payload);
    }).then((fn) => {
      unlisten = fn;
    });

    return () => {
      active = false;
      document.documentElement.classList.remove('overlay-transparent');
      document.body.classList.remove('overlay-transparent');
      unlisten?.();
    };
  }, [setItemPreview]);

  const active =
    itemPreview && itemPreview.visible !== false && itemPreview.item ? itemPreview : null;

  const syncWindowSize = useCallback(() => {
    const el = contentRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
    if (inTauri && (rect.width < 120 || rect.height < 60)) {
      return;
    }
    const maxH = Math.max(
      420,
      Math.min(
        860,
        (typeof window !== 'undefined' && window.screen?.availHeight
          ? window.screen.availHeight
          : 900) - 32,
      ),
    );
    const w = Math.max(260, Math.min(400, Math.ceil(rect.width) + 2));
    const h = Math.max(120, Math.min(maxH, Math.ceil(rect.height) + 2));
    if (Math.abs(w - lastSizeRef.current.w) <= 1 && Math.abs(h - lastSizeRef.current.h) <= 1) {
      return;
    }
    lastSizeRef.current = { w, h };
    void resizeWindow('item-preview', w, h).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!active) {
      lastSizeRef.current = { w: 0, h: 0 };
      return;
    }
    const el = contentRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => syncWindowSize());
    ro.observe(el);
    return () => ro.disconnect();
  }, [active, syncWindowSize]);

  useLayoutEffect(() => {
    if (!active) return;
    syncWindowSize();
  }, [active, syncWindowSize]);

  if (!active || !active.item) {
    if (isTauriRuntime()) {
      return null;
    }
    return (
      <div className="h-screen w-full flex items-center justify-center bg-transparent pointer-events-none select-none p-4">
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full border border-border-default bg-bg-overlay/80 text-[11px] text-text-muted">
          <Eye size={13} className="text-gold-mid" />
          <span>{t('preview.no_mods')}</span>
        </div>
      </div>
    );
  }

  const listing = active.listing ?? null;
  const priceText = listing ? formatListingPrice(listing) : undefined;
  const inTauri = isTauriRuntime();

  if (inTauri) {
    return (
      <div ref={contentRef} className="inline-block w-[360px] bg-transparent pointer-events-none p-0">
        <ItemTooltipCard
          item={active.item}
          iconUrlOverride={listing?.icon_url || active.item.icon_url}
          priceText={priceText}
          seller={listing?.seller || undefined}
          ageText={listing?.age_text || undefined}
          goldFee={listing?.gold_fee ?? null}
          equippedSlot={active.equipped_slot || undefined}
          isEquipped={Boolean(active.equipped_slot)}
          className="!shadow-none max-h-[840px]"
        />
      </div>
    );
  }

  const hasAnchor =
    typeof active.anchor_x === 'number' &&
    typeof active.anchor_y === 'number' &&
    Number.isFinite(active.anchor_x) &&
    Number.isFinite(active.anchor_y);

  const clampedStyle = hasAnchor
    ? {
        position: 'fixed' as const,
        left: Math.max(8, Math.min(window.innerWidth - 368, active.anchor_x!)),
        top: Math.max(8, Math.min(window.innerHeight - 360, active.anchor_y!)),
      }
    : undefined;

  return (
    <div
      className={`h-screen w-full bg-transparent pointer-events-none p-2 ${
        hasAnchor ? '' : 'flex items-start justify-start'
      }`.trim()}
    >
      <div ref={contentRef} style={clampedStyle} className="max-w-[360px] w-full pointer-events-none">
        <ItemTooltipCard
          item={active.item}
          iconUrlOverride={listing?.icon_url || active.item.icon_url}
          priceText={priceText}
          seller={listing?.seller || undefined}
          ageText={listing?.age_text || undefined}
          goldFee={listing?.gold_fee ?? null}
          equippedSlot={active.equipped_slot || undefined}
          isEquipped={Boolean(active.equipped_slot)}
          className="!shadow-none"
        />
      </div>
    </div>
  );
}

export default ItemPreviewWindow;
