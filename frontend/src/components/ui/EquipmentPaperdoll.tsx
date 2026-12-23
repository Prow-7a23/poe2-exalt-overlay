import { useEffect, useState } from 'react';
import {
  ClipboardPaste,
  Crown,
  FlaskConical,
  Footprints,
  Gem,
  Hand,
  Search,
  Shield,
  Shirt,
  Sparkles,
  Sword,
  Trash2,
  type LucideIcon,
} from 'lucide-react';
import { t } from '@/i18n';
import { resolveIconUrl } from '@/ipc/commands';
import type { ParsedItem } from '@/ipc/types';
import { ItemIcon } from './ItemIcon';

/** Exact 21 canonical equipment slots matching `crates/poe2-analysis/src/upgrade_finder.rs::SLOT_ORDER`. */
export const SLOT_ORDER = [
  'Silah (Ana El)',
  'İkinci El',
  'Kask',
  'Zırh',
  'Eldiven',
  'Çizme',
  'Kolye',
  'Kemer',
  'Yüzük 1',
  'Yüzük 2',
  'Mücevher',
  'Diğer Ekipman',
  'Silah II (Ana El)',
  'İkinci El II',
  'Silah III (Ana El)',
  'İkinci El III',
  'Can Şişesi',
  'Mana Şişesi',
  'Tılsım 1',
  'Tılsım 2',
  'Tılsım 3',
] as const;

export type CanonicalSlot = (typeof SLOT_ORDER)[number];

type WeaponSetNumber = 1 | 2 | 3;

const WEAPON_SETS: ReadonlyArray<{ set: WeaponSetNumber; roman: string; main: CanonicalSlot; off: CanonicalSlot }> = [
  { set: 1, roman: 'I', main: 'Silah (Ana El)', off: 'İkinci El' },
  { set: 2, roman: 'II', main: 'Silah II (Ana El)', off: 'İkinci El II' },
  { set: 3, roman: 'III', main: 'Silah III (Ana El)', off: 'İkinci El III' },
];

const TWO_HAND_CLASSES = new Set([
  'bows',
  'crossbows',
  'staves',
  'quarterstaves',
  'two hand swords',
  'two hand axes',
  'two hand maces',
  'talismans',
  'two hand melee',
  'all weapons',
]);

export function isTwoHandWeapon(item: ParsedItem | undefined | null): boolean {
  if (!item) return false;
  const cls = item.item_class.trim().toLowerCase();
  if (TWO_HAND_CLASSES.has(cls) || cls.includes('two hand')) {
    return true;
  }
  return item.raw_text.toLowerCase().includes('item class: two hand');
}

function rarityBorderClass(rarity: string | undefined): string {
  switch ((rarity ?? '').trim().toLowerCase()) {
    case 'magic':
      return 'border-rarity-magic-border bg-rarity-magic-bg/75';
    case 'rare':
      return 'border-rarity-rare-border bg-rarity-rare-bg/75';
    case 'unique':
      return 'border-rarity-unique-border bg-rarity-unique-bg/80';
    case 'currency':
      return 'border-rarity-currency-border bg-rarity-currency-bg/75';
    case 'gem':
      return 'border-rarity-gem-border bg-rarity-gem-bg/75';
    default:
      return 'border-rarity-normal-border bg-rarity-normal-bg/75';
  }
}

function slotIcon(slot: CanonicalSlot): LucideIcon {
  if (slot.startsWith('Silah')) return Sword;
  if (slot.startsWith('İkinci El')) return Shield;
  if (slot === 'Kask') return Crown;
  if (slot === 'Zırh') return Shirt;
  if (slot === 'Eldiven') return Hand;
  if (slot === 'Çizme') return Footprints;
  if (slot === 'Can Şişesi' || slot === 'Mana Şişesi') return FlaskConical;
  if (slot.startsWith('Tılsım') || slot === 'Kolye' || slot === 'Mücevher') return Gem;
  return Sparkles;
}

export interface EquipmentPaperdollProps {
  equipped: ReadonlyArray<[string, ParsedItem]>;
  selectedSlot?: string | null;
  highlightedSlot?: string | null;
  onSelectSlot: (slot: CanonicalSlot) => void;
  onPasteSlot?: (slot: CanonicalSlot, weaponSet: WeaponSetNumber) => void;
  onClearSlot?: (slot: CanonicalSlot) => void;
  onSearchUpgrade?: (slot: CanonicalSlot, item: ParsedItem | null) => void;
  className?: string;
}

interface SlotCellProps {
  slot: CanonicalSlot;
  item?: ParsedItem;
  mirrorFrom2H?: ParsedItem;
  selected: boolean;
  highlighted: boolean;
  compact?: boolean;
  onSelect: () => void;
  onContextPaste?: () => void;
  className?: string;
}

function SlotCell({
  slot,
  item,
  mirrorFrom2H,
  selected,
  highlighted,
  compact = false,
  onSelect,
  onContextPaste,
  className = '',
}: SlotCellProps) {
  const Icon = slotIcon(slot);
  const label = t(`slot.${slot}`);
  const effectiveItem = item ?? mirrorFrom2H;
  const isShadow = !item && Boolean(mirrorFrom2H);
  const iconSrc = effectiveItem ? resolveIconUrl(effectiveItem.icon_url) : '';

  const baseBorder = effectiveItem
    ? rarityBorderClass(effectiveItem.rarity)
    : 'border-border-default bg-bg-input/85 hover:border-border-hover hover:bg-bg-elevated/80';

  const focusRing =
    selected || highlighted
      ? 'ring-2 ring-border-gold-bright border-border-gold-bright'
      : '';

  const title = item
    ? `${label}: ${item.name || item.base_type}`
    : mirrorFrom2H
      ? `${label} (2H: ${mirrorFrom2H.name || mirrorFrom2H.base_type})`
      : t('doll.empty_slot_tip', { slot: label });

  return (
    <button
      type="button"
      data-slot={slot}
      aria-label={label}
      aria-pressed={selected}
      title={title}
      onClick={onSelect}
      onContextMenu={(e) => {
        if (onContextPaste) {
          e.preventDefault();
          onSelect();
          onContextPaste();
        }
      }}
      className={`relative rounded-md border flex flex-col items-center justify-center p-1.5 text-center transition-all cursor-pointer overflow-hidden ${baseBorder} ${focusRing} ${
        isShadow ? 'opacity-45 border-dashed' : ''
      } ${compact ? 'min-h-[46px]' : 'min-h-[58px]'} ${className}`.trim()}
    >
      {iconSrc ? (
        <ItemIcon
          src={iconSrc}
          alt={effectiveItem?.name || label}
          className={`${compact ? 'w-7 h-7' : 'w-9 h-9'} object-contain pointer-events-none`}
          loading="lazy"
        />
      ) : (
        <Icon
          size={compact ? 15 : 18}
          strokeWidth={1.7}
          className={effectiveItem ? 'text-gold-light' : 'text-text-subtle'}
        />
      )}

      <span className="mt-0.5 max-w-full truncate text-[9px] font-semibold leading-tight text-text-secondary">
        {effectiveItem ? effectiveItem.name || effectiveItem.base_type || label : label}
      </span>

      {isShadow ? (
        <span className="absolute top-0.5 right-0.5 px-1 rounded bg-bg-void/90 border border-border-default text-[8px] font-bold text-text-muted">
          2H
        </span>
      ) : null}
    </button>
  );
}

/**
 * Interactive PoE2 SVG-silhouetted equipment paperdoll covering all 21 canonical slots,
 * 3 weapon sets (I/II/III), 2H off-hand mirror shadows, rarity borders, and slot quick actions.
 */
export function EquipmentPaperdoll({
  equipped,
  selectedSlot = null,
  highlightedSlot = null,
  onSelectSlot,
  onPasteSlot,
  onClearSlot,
  onSearchUpgrade,
  className = '',
}: EquipmentPaperdollProps) {
  const [weaponSet, setWeaponSet] = useState<WeaponSetNumber>(1);

  const slotMap = new Map<string, ParsedItem>(equipped);
  const activeSetMeta = WEAPON_SETS.find((s) => s.set === weaponSet) ?? WEAPON_SETS[0]!;

  useEffect(() => {
    if (!highlightedSlot) return;
    if (highlightedSlot === 'Silah II (Ana El)' || highlightedSlot === 'İkinci El II') {
      setWeaponSet(2);
    } else if (highlightedSlot === 'Silah III (Ana El)' || highlightedSlot === 'İkinci El III') {
      setWeaponSet(3);
    } else if (highlightedSlot === 'Silah (Ana El)' || highlightedSlot === 'İkinci El') {
      setWeaponSet(1);
    }
  }, [highlightedSlot]);

  const mainWeapon = slotMap.get(activeSetMeta.main);
  const offHand = slotMap.get(activeSetMeta.off);
  const offHandMirror = !offHand && isTwoHandWeapon(mainWeapon) ? mainWeapon : undefined;

  const activeSlot =
    SLOT_ORDER.find((s) => s === (selectedSlot ?? highlightedSlot)) ?? activeSetMeta.main;
  const activeItem = slotMap.get(activeSlot) ?? null;

  const isSelected = (slot: CanonicalSlot) => selectedSlot === slot;
  const isHighlighted = (slot: CanonicalSlot) => highlightedSlot === slot;

  return (
    <section
      className={`rounded-lg border border-border-default bg-bg-card p-3 flex flex-col gap-2.5 ${className}`.trim()}
    >
      {/* Weapon Set Tabs (I / II / III) */}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] font-bold uppercase tracking-wider text-text-header">
          {t('dash.build.weapon_set')}
        </span>
        <div
          role="tablist"
          aria-label={t('dash.build.weapon_set')}
          className="inline-flex items-center gap-1 p-0.5 rounded-md bg-bg-mode border border-border-default"
        >
          {WEAPON_SETS.map((ws) => {
            const active = ws.set === weaponSet;
            return (
              <button
                key={ws.set}
                type="button"
                role="tab"
                aria-selected={active}
                title={t('doll.weapon_set_tip', { num: ws.roman })}
                onClick={() => setWeaponSet(ws.set)}
                className={`px-2.5 py-0.5 rounded text-[11px] font-bold border cursor-pointer transition-colors ${
                  active
                    ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                    : 'border-transparent text-text-muted hover:text-text-primary hover:bg-bg-elevated'
                }`}
              >
                {ws.roman}
              </button>
            );
          })}
        </div>
      </div>

      {/* Silhouette Grid */}
      <div className="relative rounded-md border border-border-subtle bg-bg-studio p-2.5 overflow-hidden">
        {/* Subtle SVG Humanoid Silhouette Backdrop */}
        <svg
          aria-hidden="true"
          viewBox="0 0 240 280"
          className="pointer-events-none absolute inset-0 w-full h-full opacity-[0.09] text-gold-mid"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
        >
          <circle cx="120" cy="40" r="22" />
          <path d="M88 76 L152 76 L168 158 L148 164 L142 122 L142 192 L98 192 L98 122 L92 164 L72 158 Z" />
          <path d="M98 192 L88 262 M142 192 L152 262" />
        </svg>

        <div className="relative grid grid-cols-4 gap-1.5">
          {/* Row 1: Main Hand / Helm / Amulet / Off Hand */}
          <SlotCell
            slot={activeSetMeta.main}
            item={mainWeapon}
            selected={isSelected(activeSetMeta.main)}
            highlighted={isHighlighted(activeSetMeta.main)}
            onSelect={() => onSelectSlot(activeSetMeta.main)}
            onContextPaste={onPasteSlot ? () => onPasteSlot(activeSetMeta.main, weaponSet) : undefined}
            className="row-span-2"
          />
          <SlotCell
            slot="Kask"
            item={slotMap.get('Kask')}
            selected={isSelected('Kask')}
            highlighted={isHighlighted('Kask')}
            onSelect={() => onSelectSlot('Kask')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Kask', weaponSet) : undefined}
            className="col-span-2"
          />
          <SlotCell
            slot={activeSetMeta.off}
            item={offHand}
            mirrorFrom2H={offHandMirror}
            selected={isSelected(activeSetMeta.off)}
            highlighted={isHighlighted(activeSetMeta.off)}
            onSelect={() => onSelectSlot(activeSetMeta.off)}
            onContextPaste={onPasteSlot ? () => onPasteSlot(activeSetMeta.off, weaponSet) : undefined}
            className="row-span-2"
          />

          {/* Row 2: Body Armour */}
          <SlotCell
            slot="Zırh"
            item={slotMap.get('Zırh')}
            selected={isSelected('Zırh')}
            highlighted={isHighlighted('Zırh')}
            onSelect={() => onSelectSlot('Zırh')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Zırh', weaponSet) : undefined}
            className="col-span-2 min-h-[76px]"
          />

          {/* Row 3: Ring 1 / Amulet / Belt / Ring 2 */}
          <SlotCell
            slot="Yüzük 1"
            item={slotMap.get('Yüzük 1')}
            selected={isSelected('Yüzük 1')}
            highlighted={isHighlighted('Yüzük 1')}
            compact
            onSelect={() => onSelectSlot('Yüzük 1')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Yüzük 1', weaponSet) : undefined}
          />
          <SlotCell
            slot="Kolye"
            item={slotMap.get('Kolye')}
            selected={isSelected('Kolye')}
            highlighted={isHighlighted('Kolye')}
            compact
            onSelect={() => onSelectSlot('Kolye')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Kolye', weaponSet) : undefined}
          />
          <SlotCell
            slot="Kemer"
            item={slotMap.get('Kemer')}
            selected={isSelected('Kemer')}
            highlighted={isHighlighted('Kemer')}
            compact
            onSelect={() => onSelectSlot('Kemer')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Kemer', weaponSet) : undefined}
          />
          <SlotCell
            slot="Yüzük 2"
            item={slotMap.get('Yüzük 2')}
            selected={isSelected('Yüzük 2')}
            highlighted={isHighlighted('Yüzük 2')}
            compact
            onSelect={() => onSelectSlot('Yüzük 2')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Yüzük 2', weaponSet) : undefined}
          />

          {/* Row 4: Gloves / Boots / Jewel / Other */}
          <SlotCell
            slot="Eldiven"
            item={slotMap.get('Eldiven')}
            selected={isSelected('Eldiven')}
            highlighted={isHighlighted('Eldiven')}
            compact
            onSelect={() => onSelectSlot('Eldiven')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Eldiven', weaponSet) : undefined}
          />
          <SlotCell
            slot="Çizme"
            item={slotMap.get('Çizme')}
            selected={isSelected('Çizme')}
            highlighted={isHighlighted('Çizme')}
            compact
            onSelect={() => onSelectSlot('Çizme')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Çizme', weaponSet) : undefined}
          />
          <SlotCell
            slot="Mücevher"
            item={slotMap.get('Mücevher')}
            selected={isSelected('Mücevher')}
            highlighted={isHighlighted('Mücevher')}
            compact
            onSelect={() => onSelectSlot('Mücevher')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Mücevher', weaponSet) : undefined}
          />
          <SlotCell
            slot="Diğer Ekipman"
            item={slotMap.get('Diğer Ekipman')}
            selected={isSelected('Diğer Ekipman')}
            highlighted={isHighlighted('Diğer Ekipman')}
            compact
            onSelect={() => onSelectSlot('Diğer Ekipman')}
            onContextPaste={onPasteSlot ? () => onPasteSlot('Diğer Ekipman', weaponSet) : undefined}
          />
        </div>

        {/* Row 5: Flasks & Charms (5 slots) */}
        <div className="relative mt-1.5 grid grid-cols-5 gap-1.5">
          {(['Can Şişesi', 'Mana Şişesi', 'Tılsım 1', 'Tılsım 2', 'Tılsım 3'] as const).map((slot) => (
            <SlotCell
              key={slot}
              slot={slot}
              item={slotMap.get(slot)}
              selected={isSelected(slot)}
              highlighted={isHighlighted(slot)}
              compact
              onSelect={() => onSelectSlot(slot)}
              onContextPaste={onPasteSlot ? () => onPasteSlot(slot, weaponSet) : undefined}
            />
          ))}
        </div>
      </div>

      {/* Quick Actions for Selected Slot */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-border-subtle">
        <div className="min-w-0">
          <div className="text-[11px] font-bold text-gold-light truncate">
            {t(`slot.${activeSlot}`)}
          </div>
          <div className="text-[10px] text-text-muted truncate">
            {activeItem ? activeItem.name || activeItem.base_type : '—'}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {onPasteSlot ? (
            <button
              type="button"
              onClick={() => onPasteSlot(activeSlot, weaponSet)}
              title={t('doll.ctx.paste', { slot: t(`slot.${activeSlot}`) })}
              className="inline-flex items-center gap-1 px-2 py-1 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-primary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer transition-colors"
            >
              <ClipboardPaste size={11} />
              <span>{t('dash.upg.paste_slot_btn')}</span>
            </button>
          ) : null}
          {onSearchUpgrade ? (
            <button
              type="button"
              onClick={() => onSearchUpgrade(activeSlot, activeItem)}
              title={t('doll.ctx.custom_search', { slot: t(`slot.${activeSlot}`) })}
              className="inline-flex items-center gap-1 px-2 py-1 rounded border border-border-gold bg-gold-chip-bg text-[10px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer transition-colors"
            >
              <Search size={11} />
              <span>{t('dash.upg.search_btn')}</span>
            </button>
          ) : null}
          {onClearSlot && activeItem ? (
            <button
              type="button"
              onClick={() => onClearSlot(activeSlot)}
              title={t('doll.ctx.remove')}
              aria-label={t('doll.ctx.remove')}
              className="inline-flex items-center justify-center p-1 rounded border border-border-default bg-bg-chip text-text-muted hover:border-status-error-border hover:bg-status-error-bg hover:text-status-error-text cursor-pointer transition-colors"
            >
              <Trash2 size={11} />
            </button>
          ) : null}
        </div>
      </div>
    </section>
  );
}
