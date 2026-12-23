import { useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  ClipboardPaste,
  ExternalLink,
  FlaskConical,
  Globe,
  Play,
  ScanText,
} from 'lucide-react';
import {
  GradePill,
  ItemTooltipCard,
  ResizableTable,
  StatusBanner,
  VerdictPill,
} from '@/components/ui';
import { t } from '@/i18n';
import { openWindow, parseItemText, priceCheckText } from '@/ipc/commands';
import type { ParsedItem, PriceCheckResponse, TradeFilterRow } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

interface ClientLangOption {
  code: string;
  label: string;
}

/** All 11 Path of Exile 2 client languages supported by the normalizer. */
const CLIENT_LANGUAGES: ReadonlyArray<ClientLangOption> = [
  { code: 'en', label: 'EN · English' },
  { code: 'tr', label: 'TR · Türkçe' },
  { code: 'fr', label: 'FR · Français' },
  { code: 'de', label: 'DE · Deutsch' },
  { code: 'pt', label: 'PT · Português' },
  { code: 'ru', label: 'RU · Русский' },
  { code: 'th', label: 'TH · ไทย' },
  { code: 'tw', label: 'TW · 繁體中文' },
  { code: 'es', label: 'ES · Español' },
  { code: 'kr', label: 'KR · 한국어' },
  { code: 'jp', label: 'JP · 日本語' },
];

const SAMPLE_EN_RARE_BOW = `Item Class: Bows
Rarity: Rare
Vortex Song
Gemini Bow
--------
Quality: +14% (augmented)
Physical Damage: 88-165 (augmented)
Elemental Damage: 24-48 (augmented), 14-82 (augmented)
Critical Hit Chance: 7.40% (augmented)
Attacks per Second: 1.38 (augmented)
--------
Requirements:
Level: 78
Dex: 194
--------
Sockets: S S
--------
Item Level: 81
--------
Bow Attacks fire an additional Arrow (implicit)
--------
{ Prefix Modifier "Cruel" (Tier: 2) — Damage, Physical, Attack }
142(135-154)% increased Physical Damage
{ Prefix Modifier "Glaciating" (Tier: 2) — Damage, Elemental, Cold, Attack }
Adds 24(21-28) to 48(42-55) Cold Damage
{ Prefix Modifier "Shocking" (Tier: 1) — Damage, Elemental, Lightning, Attack }
Adds 14(10-18) to 82(74-95) Lightning Damage
{ Suffix Modifier "of Skill" (Tier: 1) — Attack }
+4 to Level of all Projectile Skills
{ Suffix Modifier "of Precision" (Tier: 2) — Critical }
+2.40(2.00-2.60)% to Critical Hit Chance
{ Suffix Modifier "of Celebration" (Tier: 2) — Attack, Speed }
19(17-21)% increased Attack Speed`;

const SAMPLE_TR_MAGIC_ARMOUR = `Eşya Sınıfı: Gövde Zırhı
Nadirlik: Büyülü
Mors Kalınlaştırılmış Kolezyum Zırhı
--------
Zırh: 727 (augmented)
--------
Gerektirdiği: Seviye 54, 86 Kuv
--------
Eşya Seviyesi: 57
--------
{ Yerleşik Değiştirici }
Cannot be Light Stunned
--------
{ Ön Ek Değiştirici "Kalınlaştırılmış" (Kademe: 4) — Zırh }
%74(68-79) zırh artışı
{ Son Ek Değiştirici "Mors" (Kademe: 4) — Elemental, Soğuk, Direnç }
Soğuk Direncine %+26(26-30)`;

const SAMPLE_DJINN_BARYA = `Item Class: Trial Coins
Rarity: Currency
Djinn Barya
--------
Area Level: 60
Number of Trials: 3
--------
Item Level: 60`;

const SAMPLE_MAGIC_WAYSTONE = `Item Class: Waystones
Rarity: Magic
Waystone (Tier 1) of Drought
--------
Monster Level: 65
Revives Available: 5
Pack Size: +7% (augmented)
Waystone Drop Chance: +15% (augmented)
--------
Item Level: 60
--------
{ Suffix Modifier "of Drought" (Tier: 1) }
Players gain 21% reduced Flask Charges
--------
Can be used in a Map Device, allowing you to enter a Map. Waystones can only be used once.`;

const SAMPLE_UNIQUE_GLOVES = `Item Class: Gloves
Rarity: Unique
Howa's Hand of Wisdom
Sectioned Gauntlets
--------
Quality: +20% (augmented)
Evasion Rating: 142 (augmented)
Energy Shield: 54 (augmented)
--------
Requirements:
Level: 65
Dex: 58
Int: 58
--------
Sockets: S
--------
Item Level: 78
--------
+24(20-30) to Dexterity
+28(20-30) to Intelligence
12(10-15)% increased Attack Speed
Adds 1 to 10 Lightning Damage to Attacks per 10 Intelligence`;

interface SamplePreset {
  id: string;
  label: string;
  clientLang: string;
  text: string;
}

const BUILTIN_SAMPLES: ReadonlyArray<SamplePreset> = [
  { id: 'en_bow', label: 'EN Rare Bow', clientLang: 'en', text: SAMPLE_EN_RARE_BOW },
  { id: 'tr_armour', label: 'TR Magic Armour', clientLang: 'tr', text: SAMPLE_TR_MAGIC_ARMOUR },
  { id: 'barya', label: 'Djinn Barya', clientLang: 'en', text: SAMPLE_DJINN_BARYA },
  { id: 'waystone', label: 'Magic Waystone', clientLang: 'en', text: SAMPLE_MAGIC_WAYSTONE },
  { id: 'unique_gloves', label: 'Unique Gloves', clientLang: 'en', text: SAMPLE_UNIQUE_GLOVES },
];

/** Tab 8: Multi-language (11 PoE 2 client languages) item text sandbox with parser & price-check output. */
export function TestTab() {
  const language = useAppStore((s) => s.language);
  const setGlobalPriceCheck = useAppStore((s) => s.setPriceCheck);
  const showToast = useAppStore((s) => s.showToast);

  const [clientLang, setClientLang] = useState<string>('en');
  const [itemText, setItemText] = useState<string>(SAMPLE_EN_RARE_BOW);
  const [parsedItem, setParsedItem] = useState<ParsedItem | null>(null);
  const [priceCheck, setPriceCheck] = useState<PriceCheckResponse | null>(null);
  const [busy, setBusy] = useState<'parse' | 'check' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runParse = async (rawOverride?: string) => {
    const raw = (rawOverride ?? itemText).trim();
    if (!raw) return;
    setBusy('parse');
    setError(null);
    try {
      const parsed = await parseItemText(raw);
      setParsedItem(parsed);
      setPriceCheck(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const runPriceCheck = async (rawOverride?: string, openOverlay = false) => {
    const raw = (rawOverride ?? itemText).trim();
    if (!raw) return;
    setBusy('check');
    setError(null);
    try {
      const resp = await priceCheckText(raw, true);
      setPriceCheck(resp);
      setParsedItem(resp.context.item);
      setGlobalPriceCheck(resp);
      if (openOverlay) {
        await openWindow('price-overlay');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const handleLoadSample = (sample: SamplePreset) => {
    setClientLang(sample.clientLang);
    setItemText(sample.text);
    void runPriceCheck(sample.text, false);
  };

  const handlePaste = async () => {
    setError(null);
    try {
      if (typeof navigator === 'undefined' || !navigator.clipboard?.readText) {
        setError('Clipboard read unavailable in this browser context — paste manually with Ctrl+V.');
        return;
      }
      const text = await navigator.clipboard.readText();
      if (!text.trim()) {
        showToast('Clipboard is empty.', 'warning');
        return;
      }
      setItemText(text);
      void runPriceCheck(text, false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const filterColumns = useMemo<ColumnDef<TradeFilterRow, unknown>[]>(
    () => [
      {
        id: 'enabled',
        accessorKey: 'enabled',
        header: () => 'On',
        size: 48,
        meta: { align: 'center' },
        cell: ({ getValue }) => (
          <span
            className={`text-[10px] font-bold ${
              getValue() ? 'text-status-success-text' : 'text-text-subtle'
            }`}
          >
            {getValue() ? '✓' : '—'}
          </span>
        ),
      },
      {
        id: 'label',
        accessorKey: 'label',
        header: () => 'Stat / Filter',
        size: 240,
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="truncate font-medium text-text-primary">{row.original.label}</span>
            {row.original.is_key_mod ? (
              <span className="shrink-0 px-1 py-0 rounded bg-gold-bg border border-border-gold-pill text-[9px] font-bold text-gold-bright">
                KEY
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: 'origin_tag',
        accessorKey: 'origin_tag',
        header: () => 'Origin',
        size: 80,
        meta: { align: 'center' },
        cell: ({ row }) => (
          <span className="text-[10px] text-text-chip uppercase">
            {[row.original.origin_tag, row.original.tier_tag].filter(Boolean).join('·') || '—'}
          </span>
        ),
      },
      {
        id: 'stat_id',
        accessorKey: 'stat_id',
        header: () => 'Stat ID',
        size: 180,
        cell: ({ getValue }) => (
          <span className="truncate font-mono text-[10px] text-text-muted">
            {String(getValue() ?? '—')}
          </span>
        ),
      },
      {
        id: 'min_val',
        accessorFn: (row) => row.min_val ?? row.value ?? null,
        header: () => 'Min / Val',
        size: 88,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const min = row.original.min_val ?? row.original.value;
          const max = row.original.max_val;
          return (
            <span className="tabular-nums text-gold-light font-semibold">
              {min ?? '—'}
              {max !== null && max !== undefined ? `–${max}` : ''}
            </span>
          );
        },
      },
    ],
    [],
  );

  const filterRows = priceCheck?.context.filter_rows ?? [];
  const pseudoEntries = parsedItem ? Object.entries(parsedItem.pseudo_totals) : [];

  return (
    <div className="flex flex-col gap-3 p-3.5 min-w-0 text-text-primary">
      {/* Header & Language Selector */}
      <section className="rounded-lg border border-border-gold bg-bg-gold-card p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-gold-bright flex items-center gap-1.5">
              <FlaskConical size={15} />
              <span>{t('dash.tab.test', undefined, language)}</span>
            </h2>
            <p className="text-[11px] text-text-muted">{t('dash.test.info', undefined, language)}</p>
          </div>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-border-gold-dim bg-bg-void/70 text-[10px] font-bold text-gold-light">
            <Globe size={12} />
            <span>11 PoE 2 Client Languages</span>
          </span>
        </div>

        {/* 11 Client Languages Bar */}
        <div className="flex flex-wrap gap-1.5">
          {CLIENT_LANGUAGES.map((entry) => {
            const active = clientLang === entry.code;
            return (
              <button
                key={entry.code}
                type="button"
                onClick={() => setClientLang(entry.code)}
                className={`px-2 py-0.5 rounded border text-[10px] font-semibold cursor-pointer transition-colors ${
                  active
                    ? 'border-border-gold-focus bg-gold-chip-bg text-gold-light'
                    : 'border-border-subtle bg-bg-chip text-text-muted hover:text-text-primary hover:border-border-hover'
                }`}
              >
                {entry.label}
              </button>
            );
          })}
        </div>

        {/* 5 Built-in Sample Buttons */}
        <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-border-subtle">
          <span className="text-[10px] font-bold uppercase tracking-wider text-text-header mr-1">Samples:</span>
          {BUILTIN_SAMPLES.map((sample) => (
            <button
              key={sample.id}
              type="button"
              onClick={() => handleLoadSample(sample)}
              className="px-2.5 py-1 rounded border border-border-default bg-bg-input hover:border-border-gold-focus hover:text-gold-bright text-[11px] font-semibold text-text-secondary cursor-pointer transition-colors"
            >
              {sample.label}
            </button>
          ))}
        </div>
      </section>

      {/* Input Editor & Action Triggers */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
        <textarea
          value={itemText}
          onChange={(e) => setItemText(e.target.value)}
          rows={8}
          placeholder={t('dash.test.ph', undefined, language)}
          className="w-full rounded border border-border-input bg-bg-input p-2.5 text-[11px] font-mono text-text-primary placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none resize-y"
        />

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy !== null || !itemText.trim()}
            onClick={() => void runParse()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-text-secondary text-[11px] font-semibold cursor-pointer disabled:opacity-50"
          >
            <ScanText size={13} />
            <span>Parse Item</span>
          </button>

          <button
            type="button"
            disabled={busy !== null || !itemText.trim()}
            onClick={() => void runPriceCheck(undefined, false)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50"
          >
            <Play size={13} />
            <span>{t('dash.test.check_btn', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={busy !== null}
            onClick={() => void handlePaste()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-text-secondary text-[11px] font-semibold cursor-pointer disabled:opacity-50"
          >
            <ClipboardPaste size={13} />
            <span>{t('dash.test.paste_btn', undefined, language)}</span>
          </button>

          {priceCheck ? (
            <button
              type="button"
              onClick={() => {
                setGlobalPriceCheck(priceCheck);
                void openWindow('price-overlay');
              }}
              className="ml-auto inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-gold bg-gold-bg hover:border-border-gold-bright text-gold-bright text-[11px] font-bold cursor-pointer"
            >
              <ExternalLink size={12} />
              <span>{t('dash.shop.btn.ovl', undefined, language)}</span>
            </button>
          ) : null}
        </div>
      </section>

      {error ? <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} /> : null}

      {/* Parsed Output */}
      {parsedItem ? (
        <div className="grid grid-cols-1 xl:grid-cols-[360px_1fr] gap-3 items-start min-w-0">
          {/* Tooltip Card + Grade */}
          <section className="flex flex-col gap-2.5 items-center xl:items-stretch">
            {priceCheck?.grade ? (
              <div className="rounded-lg border border-border-gold bg-bg-gold-card p-3 space-y-2 w-full">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <GradePill grade={priceCheck.grade.grade} score={priceCheck.grade.score} />
                  <VerdictPill verdict={priceCheck.grade.verdict} />
                </div>
                {priceCheck.grade.hero_mods.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {priceCheck.grade.hero_mods.map((mod) => (
                      <span
                        key={mod}
                        className="px-1.5 py-0.5 rounded bg-gold-bg border border-border-gold-dim text-[10px] font-semibold text-gold-pale"
                      >
                        {mod}
                      </span>
                    ))}
                  </div>
                ) : null}
                {priceCheck.grade.divine_roi_note ? (
                  <div className="text-[10px] text-text-muted">{priceCheck.grade.divine_roi_note}</div>
                ) : null}
              </div>
            ) : null}

            <ItemTooltipCard
              item={parsedItem}
              iconUrlOverride={priceCheck?.icon_url || undefined}
              priceText={
                priceCheck?.trade_result?.median_exalted
                  ? `≈ ${priceCheck.trade_result.median_exalted.toFixed(1)} Ex`
                  : priceCheck?.context.economy_quote
                    ? `≈ ${priceCheck.context.economy_quote.exalted_value.toFixed(1)} Ex`
                    : undefined
              }
            />
          </section>

          {/* Stats Summary + Matched TradeFilterRows */}
          <section className="flex flex-col gap-3 min-w-0">
            <div className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light">
                  Parsed Stats Summary
                </h3>
                <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-mono text-text-muted">
                  client: {clientLang.toUpperCase()}
                </span>
              </div>

              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-[11px] tabular-nums">
                <div className="rounded border border-border-subtle bg-bg-input p-2">
                  <div className="text-[9px] uppercase text-text-subtle">Class</div>
                  <div className="font-semibold text-text-primary truncate">{parsedItem.item_class || '—'}</div>
                </div>
                <div className="rounded border border-border-subtle bg-bg-input p-2">
                  <div className="text-[9px] uppercase text-text-subtle">Rarity</div>
                  <div className="font-semibold text-gold-light">{parsedItem.rarity || '—'}</div>
                </div>
                <div className="rounded border border-border-subtle bg-bg-input p-2">
                  <div className="text-[9px] uppercase text-text-subtle">iLvl / Q</div>
                  <div className="font-semibold text-text-primary">
                    {parsedItem.item_level ?? '—'} / +{parsedItem.quality}%
                  </div>
                </div>
                <div className="rounded border border-border-subtle bg-bg-input p-2">
                  <div className="text-[9px] uppercase text-text-subtle">Mods / Sockets</div>
                  <div className="font-semibold text-text-primary">
                    {parsedItem.mods.length} / {parsedItem.rune_sockets}S
                  </div>
                </div>

                {parsedItem.weapon ? (
                  <>
                    <div className="rounded border border-border-subtle bg-bg-input p-2">
                      <div className="text-[9px] uppercase text-text-subtle">Total DPS / Q20</div>
                      <div className="font-bold text-gold-bright">
                        {parsedItem.weapon.total_dps.toFixed(1)} / {parsedItem.weapon.total_dps_q20.toFixed(1)}
                      </div>
                    </div>
                    <div className="rounded border border-border-subtle bg-bg-input p-2">
                      <div className="text-[9px] uppercase text-text-subtle">pDPS / eDPS</div>
                      <div className="font-semibold text-text-secondary">
                        {parsedItem.weapon.phys_dps.toFixed(1)} / {parsedItem.weapon.ele_dps.toFixed(1)}
                      </div>
                    </div>
                  </>
                ) : null}

                {parsedItem.armour ? (
                  <div className="rounded border border-border-subtle bg-bg-input p-2 col-span-2">
                    <div className="text-[9px] uppercase text-text-subtle">Armour / EV / ES / Spirit</div>
                    <div className="font-semibold text-text-secondary">
                      {parsedItem.armour.armour} / {parsedItem.armour.evasion} / {parsedItem.armour.energy_shield} /{' '}
                      {parsedItem.armour.spirit}
                    </div>
                  </div>
                ) : null}

                {parsedItem.waystone_tier !== null ? (
                  <div className="rounded border border-border-subtle bg-bg-input p-2 col-span-2">
                    <div className="text-[9px] uppercase text-text-subtle">Waystone</div>
                    <div className="font-semibold text-gold-light">
                      T{parsedItem.waystone_tier} · Lv {parsedItem.monster_level ?? '—'} · Pack{' '}
                      {parsedItem.waystone_pack_size ?? 0}%
                    </div>
                  </div>
                ) : null}

                {parsedItem.area_level !== null || parsedItem.num_trials !== null ? (
                  <div className="rounded border border-border-subtle bg-bg-input p-2 col-span-2">
                    <div className="text-[9px] uppercase text-text-subtle">Trial Coin</div>
                    <div className="font-semibold text-gold-light">
                      Area Lv {parsedItem.area_level ?? '—'} · {parsedItem.num_trials ?? '—'} Trials
                    </div>
                  </div>
                ) : null}
              </div>

              {pseudoEntries.length > 0 ? (
                <div className="flex flex-wrap gap-1.5 pt-1 border-t border-border-subtle">
                  {pseudoEntries.map(([key, val]) => (
                    <span
                      key={key}
                      className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] text-text-secondary tabular-nums"
                    >
                      {key}: <strong className="text-gold-light">{val}</strong>
                    </span>
                  ))}
                </div>
              ) : null}
            </div>

            <div className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2 min-w-0">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light">
                  Matched TradeFilterRows ({filterRows.length})
                </h3>
                {priceCheck?.context.mode ? (
                  <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-mono text-text-chip">
                    mode: {priceCheck.context.mode}
                  </span>
                ) : null}
              </div>

              <ResizableTable
                data={filterRows}
                columns={filterColumns}
                layoutKey="test_filters"
                getRowId={(row, idx) => `${row.stat_id ?? row.label}-${idx}`}
                maxHeight={300}
                emptyState={priceCheck ? 'No filter rows generated.' : 'Run Price Check to generate TradeFilterRows.'}
              />
            </div>
          </section>
        </div>
      ) : null}
    </div>
  );
}

export default TestTab;
