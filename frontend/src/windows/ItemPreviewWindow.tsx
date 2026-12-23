import { useEffect } from 'react';
import { Eye } from 'lucide-react';
import { ItemTooltipCard } from '@/components/ui';
import { t } from '@/i18n';
import { getLastItemPreview, isTauriRuntime } from '@/ipc/commands';
import { listenEvent } from '@/ipc/events';
import { useAppStore } from '@/store/appStore';
import { formatListingPrice } from './windowHelpers';

export function ItemPreviewWindow() {
  const itemPreview = useAppStore((s) => s.itemPreview);
  const setItemPreview = useAppStore((s) => s.setItemPreview);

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

  const hasAnchor =
    !isTauriRuntime() &&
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
      className={`h-screen w-full bg-transparent pointer-events-none ${
        isTauriRuntime() ? 'p-0' : 'p-2'
      } ${hasAnchor ? '' : 'flex items-start justify-start'}`.trim()}
    >
      <div style={clampedStyle} className="max-w-[360px] w-full pointer-events-none">
        <ItemTooltipCard
          item={active.item}
          iconUrlOverride={listing?.icon_url || active.item.icon_url}
          priceText={priceText}
          seller={listing?.seller || undefined}
          ageText={listing?.age_text || undefined}
          goldFee={listing?.gold_fee ?? null}
          equippedSlot={active.equipped_slot || undefined}
          isEquipped={Boolean(active.equipped_slot)}
        />
      </div>
    </div>
  );
}

export default ItemPreviewWindow;
