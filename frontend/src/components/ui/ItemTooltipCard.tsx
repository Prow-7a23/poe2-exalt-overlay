import { useMemo } from 'react';
import { t } from '@/i18n';
import { resolveIconUrl } from '@/ipc/commands';
import type { ItemMod, ModOrigin, ParsedItem } from '@/ipc/types';
import { ItemIcon } from './ItemIcon';

export interface ItemTooltipCardProps {
  item: ParsedItem;
  iconUrlOverride?: string;
  priceText?: string;
  seller?: string;
  ageText?: string;
  goldFee?: number | null;
  equippedSlot?: string;
  isEquipped?: boolean;
  compact?: boolean;
  className?: string;
}

interface RarityTheme {
  headerBg: string;
  border: string;
  titleText: string;
  accentLine: string;
}

function getRarityTheme(rarity: string): RarityTheme {
  switch (rarity.trim().toLowerCase()) {
    case 'magic':
      return {
        headerBg: 'bg-rarity-magic-bg',
        border: 'border-rarity-magic-border',
        titleText: 'text-rarity-magic',
        accentLine: 'bg-rarity-magic-border/70',
      };
    case 'rare':
      return {
        headerBg: 'bg-rarity-rare-bg',
        border: 'border-rarity-rare-border',
        titleText: 'text-rarity-rare',
        accentLine: 'bg-rarity-rare-border/80',
      };
    case 'unique':
      return {
        headerBg: 'bg-rarity-unique-bg',
        border: 'border-rarity-unique-border',
        titleText: 'text-rarity-unique',
        accentLine: 'bg-rarity-unique-border/80',
      };
    case 'currency':
      return {
        headerBg: 'bg-rarity-currency-bg',
        border: 'border-rarity-currency-border',
        titleText: 'text-rarity-currency',
        accentLine: 'bg-rarity-currency-border/75',
      };
    case 'gem':
      return {
        headerBg: 'bg-rarity-gem-bg',
        border: 'border-rarity-gem-border',
        titleText: 'text-rarity-gem',
        accentLine: 'bg-rarity-gem-border/75',
      };
    default:
      return {
        headerBg: 'bg-rarity-normal-bg',
        border: 'border-rarity-normal-border',
        titleText: 'text-rarity-normal',
        accentLine: 'bg-rarity-normal-border/60',
      };
  }
}

function propValueColorClass(code: number): string {
  switch (code) {
    case 1:
      return 'text-prop-modified';
    case 4:
      return 'text-prop-fire';
    case 5:
      return 'text-prop-cold';
    case 6:
      return 'text-prop-lightning';
    case 7:
      return 'text-prop-chaos';
    default:
      return 'text-prop-normal';
  }
}

const MOD_GROUP_ORDER: ReadonlyArray<ModOrigin> = [
  'implicit',
  'enchant',
  'rune',
  'fractured',
  'desecrated',
  'explicit',
  'crafted',
];

const MOD_ORIGIN_META: Record<ModOrigin, { label: string; textCls: string; badgeCls: string }> = {
  implicit: {
    label: 'IMP',
    textCls: 'text-text-secondary',
    badgeCls: 'bg-bg-chip border-border-default text-text-muted',
  },
  enchant: {
    label: 'ENC',
    textCls: 'text-status-info-text',
    badgeCls: 'bg-status-info-bg border-status-info text-status-info-text',
  },
  rune: {
    label: 'RUNE',
    textCls: 'text-rarity-gem',
    badgeCls: 'bg-rarity-gem-bg border-rarity-gem-border text-rarity-gem',
  },
  fractured: {
    label: 'FRAC',
    textCls: 'text-gold-pale',
    badgeCls: 'bg-gold-bg border-border-gold text-gold-bright',
  },
  desecrated: {
    label: 'DES',
    textCls: 'text-status-success-bright',
    badgeCls: 'bg-status-success-bg border-status-success-border text-status-success-bright',
  },
  explicit: {
    label: 'EXP',
    textCls: 'text-prop-modified',
    badgeCls: 'bg-bg-chip border-border-input text-text-chip',
  },
  crafted: {
    label: 'CRF',
    textCls: 'text-status-craft-text',
    badgeCls: 'bg-status-craft-bg border-status-craft text-status-craft-text',
  },
};

function formatTierTag(mod: ItemMod): string | null {
  if (mod.tier === null || mod.tier === undefined) return null;
  const side = mod.affix_type?.toLowerCase();
  if (side === 'prefix') return `P${mod.tier}`;
  if (side === 'suffix') return `S${mod.tier}`;
  return `T${mod.tier}`;
}

/** Authentic PoE2 dark tooltip plate with rarity header, display properties, rune sockets, grouped mods, and footer tags. */
export function ItemTooltipCard({
  item,
  iconUrlOverride,
  priceText,
  seller,
  ageText,
  goldFee = null,
  equippedSlot,
  isEquipped = false,
  compact = false,
  className = '',
}: ItemTooltipCardProps) {
  const theme = getRarityTheme(item.rarity);
  const iconSrc = resolveIconUrl(iconUrlOverride ?? item.icon_url);

  const groupedMods = useMemo(() => {
    const groups = new Map<ModOrigin, ItemMod[]>();
    for (const origin of MOD_GROUP_ORDER) {
      groups.set(origin, []);
    }
    for (const mod of item.mods) {
      const origin = groups.has(mod.origin) ? mod.origin : 'explicit';
      groups.get(origin)!.push(mod);
    }
    return MOD_GROUP_ORDER.map((origin) => ({
      origin,
      mods: groups.get(origin) ?? [],
    })).filter((entry) => entry.mods.length > 0);
  }, [item.mods]);

  const requirements: string[] = [];
  if (item.req_level !== null && item.req_level > 0) {
    requirements.push(`${t('preview.req_level')} ${item.req_level}`);
  }
  if (item.req_str !== null && item.req_str > 0) requirements.push(`${item.req_str} Str`);
  if (item.req_dex !== null && item.req_dex > 0) requirements.push(`${item.req_dex} Dex`);
  if (item.req_int !== null && item.req_int > 0) requirements.push(`${item.req_int} Int`);

  const hasSeparateTitle = Boolean(item.name && item.base_type && item.name !== item.base_type);
  const displayTitle = item.name || item.base_type || item.item_class || '—';

  const resolvedPrice =
    priceText ??
    (item.listed_price !== null && item.listed_price > 0
      ? `${item.listed_price} ${item.listed_currency || 'exalted'}`.trim()
      : null);

  const socketCount = Math.max(item.rune_sockets, item.socket_icons.length);
  const hasFooterTags =
    item.unidentified ||
    item.corrupted ||
    item.mirrored ||
    item.sanctified ||
    item.unrevealed_desecrated;

  return (
    <article
      className={`rounded-md border ${theme.border} bg-bg-void shadow-2xl overflow-hidden text-xs flex flex-col ${
        compact ? 'max-w-[300px]' : 'max-w-[360px]'
      } w-full ${className}`.trim()}
    >
      {/* Rarity Header */}
      <header className={`${theme.headerBg} px-3 py-2 border-b ${theme.border} text-center relative shrink-0`}>
        {isEquipped || equippedSlot ? (
          <div className="mb-1 flex items-center justify-center gap-1.5">
            {isEquipped ? (
              <span className="px-1.5 py-0.5 rounded bg-gold-bg border border-border-gold-pill text-[9px] font-bold uppercase tracking-wider text-gold-bright">
                {t('preview.equipped_tag')}
              </span>
            ) : null}
            {equippedSlot ? (
              <span className="px-1.5 py-0.5 rounded bg-bg-void/60 border border-border-default text-[9px] font-semibold text-text-secondary">
                {t('preview.equipped_slot', { slot: t(`slot.${equippedSlot}`) })}
              </span>
            ) : null}
          </div>
        ) : null}

        <div className="flex items-center justify-center gap-2.5">
          {iconSrc || socketCount > 0 ? (
            <div className="relative shrink-0 flex items-center justify-center">
              {iconSrc ? (
                <ItemIcon
                  src={iconSrc}
                  alt={displayTitle}
                  className={`${compact ? 'w-9 h-9' : 'w-11 h-11'} object-contain drop-shadow`}
                  loading="lazy"
                />
              ) : null}
              {socketCount > 0 ? (
                <div
                  className={`flex items-center gap-1 ${
                    iconSrc ? 'absolute -bottom-1 left-1/2 -translate-x-1/2' : ''
                  }`}
                >
                  {Array.from({ length: socketCount }).map((_, idx) => {
                    const sockSrc = resolveIconUrl(item.socket_icons[idx] ?? '');
                    return sockSrc ? (
                      <ItemIcon
                        key={idx}
                        src={sockSrc}
                        alt=""
                        className="w-3.5 h-3.5 rounded-full border border-border-gold bg-bg-void object-contain"
                      />
                    ) : (
                      <span
                        key={idx}
                        aria-hidden="true"
                        className="w-2.5 h-2.5 rounded-full border border-border-gold-bright bg-bg-void/90 shadow-inner"
                      />
                    );
                  })}
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="min-w-0">
            <div className={`font-bold leading-snug tracking-wide truncate ${compact ? 'text-xs' : 'text-[13px]'} ${theme.titleText}`}>
              {displayTitle}
            </div>
            {hasSeparateTitle ? (
              <div className={`text-[11px] font-medium truncate ${theme.titleText} opacity-90`}>
                {item.base_type}
              </div>
            ) : null}
          </div>
        </div>
      </header>

      {/* Body */}
      <div className="flex-1 min-h-0 overflow-y-auto px-3 py-2 space-y-2 text-center">
        {/* Display Properties */}
        {item.display_properties.length > 0 ? (
          <div className="space-y-0.5 text-[11px]">
            {item.display_properties.map(([label, values], idx) => (
              <div key={idx} className="leading-snug tabular-nums">
                <span className="text-text-muted">{label}</span>
                {values.length > 0 ? (
                  <>
                    <span className="text-text-muted">: </span>
                    {values.map(([valText, code], vIdx) => (
                      <span
                        key={vIdx}
                        className={`font-semibold ${propValueColorClass(code)} ${vIdx > 0 ? 'ml-1' : ''}`}
                      >
                        {valText}
                      </span>
                    ))}
                  </>
                ) : null}
              </div>
            ))}
          </div>
        ) : item.weapon ? (
          <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-0.5 text-[11px] tabular-nums">
            <span className="text-text-muted">
              DPS <span className="font-bold text-gold-bright">{item.weapon.total_dps.toFixed(1)}</span>
            </span>
            {item.weapon.phys_dps > 0 ? (
              <span className="text-text-muted">
                pDPS <span className="font-semibold text-prop-normal">{item.weapon.phys_dps.toFixed(1)}</span>
              </span>
            ) : null}
            {item.weapon.ele_dps > 0 ? (
              <span className="text-text-muted">
                eDPS <span className="font-semibold text-prop-lightning">{item.weapon.ele_dps.toFixed(1)}</span>
              </span>
            ) : null}
          </div>
        ) : null}

        {/* Requirements & Item Level */}
        {requirements.length > 0 || item.item_level !== null ? (
          <div className={`pt-1.5 border-t border-border-subtle space-y-0.5 text-[11px] tabular-nums`}>
            {requirements.length > 0 ? (
              <div className="text-text-muted">
                {t('preview.requires')}:{' '}
                <span className="text-text-primary font-medium">{requirements.join(', ')}</span>
              </div>
            ) : null}
            {item.item_level !== null ? (
              <div className="text-text-muted">
                {t('preview.ilvl')}:{' '}
                <span className="text-text-primary font-semibold">{item.item_level}</span>
              </div>
            ) : null}
          </div>
        ) : null}

        {/* Grouped Mods */}
        {groupedMods.length > 0 ? (
          groupedMods.map((group) => {
            const meta = MOD_ORIGIN_META[group.origin];
            return (
              <div key={group.origin} className="pt-1.5 border-t border-border-subtle space-y-1">
                {group.mods.map((mod, mIdx) => {
                  const tierTag = formatTierTag(mod);
                  return (
                    <div key={mIdx} className="flex items-start justify-center gap-1.5 leading-snug text-[11px]">
                      <span
                        className={`shrink-0 mt-[1px] px-1 py-0 rounded border text-[9px] font-bold tracking-tight ${meta.badgeCls}`}
                      >
                        {tierTag ? `${meta.label}·${tierTag}` : meta.label}
                      </span>
                      <span className={`font-medium ${meta.textCls} break-words text-left`}>
                        {mod.raw_text || mod.clean_text}
                      </span>
                    </div>
                  );
                })}
              </div>
            );
          })
        ) : (
          <div className="pt-1.5 border-t border-border-subtle text-[11px] text-text-subtle italic">
            {t('preview.no_mods')}
          </div>
        )}

        {/* Footer Tags */}
        {hasFooterTags ? (
          <div className="pt-1.5 border-t border-border-subtle flex flex-wrap items-center justify-center gap-1.5 text-[10px] font-bold uppercase tracking-wider">
            {item.corrupted ? (
              <span className="px-1.5 py-0.5 rounded bg-status-error-bg border border-status-error-border text-status-error-text">
                {t('preview.corrupted')}
              </span>
            ) : null}
            {item.mirrored ? (
              <span className="px-1.5 py-0.5 rounded bg-status-info-bg border border-status-info text-status-info-text">
                Mirrored
              </span>
            ) : null}
            {item.sanctified ? (
              <span className="px-1.5 py-0.5 rounded bg-gold-bg border border-border-gold-bright text-gold-bright">
                Sanctified
              </span>
            ) : null}
            {item.unidentified ? (
              <span className="px-1.5 py-0.5 rounded bg-status-error-bg border border-status-error-border text-status-error-text">
                Unidentified
              </span>
            ) : null}
            {item.unrevealed_desecrated ? (
              <span className="px-1.5 py-0.5 rounded bg-status-success-bg border border-status-success-border text-status-success-bright">
                Unrevealed Desecrated
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      {/* Price / Seller Footer */}
      {resolvedPrice || seller || ageText || goldFee !== null ? (
        <footer className="shrink-0 px-3 py-1.5 bg-bg-header border-t border-border-subtle flex flex-wrap items-center justify-between gap-2 text-[10px] tabular-nums">
          <div className="flex items-center gap-1.5 min-w-0">
            {resolvedPrice ? (
              <span className="font-bold text-gold-bright">{resolvedPrice}</span>
            ) : null}
            {goldFee !== null && goldFee > 0 ? (
              <span className="text-text-muted">{t('preview.fee', { gold: goldFee.toLocaleString() })}</span>
            ) : null}
          </div>
          <div className="flex items-center gap-2 text-text-muted min-w-0">
            {seller ? <span className="truncate">{t('preview.seller', { seller })}</span> : null}
            {ageText ? <span className="shrink-0">{t('preview.listed_age', { age: ageText })}</span> : null}
          </div>
        </footer>
      ) : null}
    </article>
  );
}
