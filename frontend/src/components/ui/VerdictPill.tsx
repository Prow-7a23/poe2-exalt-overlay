import { t } from '@/i18n';

export type VerdictTone = 'success' | 'warning' | 'danger' | 'error' | 'info' | 'craft' | 'gold' | 'neutral';

export interface VerdictPillProps {
  verdict: string;
  label?: string;
  tone?: VerdictTone;
  className?: string;
}

const TONE_CLASSES: Record<VerdictTone, string> = {
  success: 'bg-status-success-bg border-status-success-border text-status-success-text',
  warning: 'bg-status-warning-bg border-status-warning-border text-status-warning-text',
  danger: 'bg-status-danger-bg border-status-danger text-status-danger-text',
  error: 'bg-status-error-bg border-status-error-border text-status-error-text',
  info: 'bg-status-info-bg border-status-info text-status-info-text',
  craft: 'bg-status-craft-bg border-status-craft text-status-craft-text',
  gold: 'bg-gold-bg border-border-gold-pill text-gold-bright',
  neutral: 'bg-grade-c-bg border-grade-c-border text-grade-c-text',
};

function resolveVerdictMeta(raw: string): { tone: VerdictTone; label: string } {
  const key = raw.trim().toLowerCase();
  switch (key) {
    case 'sell':
      return { tone: 'gold', label: t('overlay.grade.verdict.sell') };
    case 'keep':
      return { tone: 'success', label: t('overlay.grade.verdict.keep') };
    case 'hold':
      return { tone: 'warning', label: 'HOLD' };
    case 'craft':
      return { tone: 'craft', label: t('overlay.grade.verdict.craft') };
    case 'disenchant':
      return { tone: 'neutral', label: t('overlay.grade.verdict.disenchant') };
    case 'big_upgrade':
      return { tone: 'gold', label: t('upg.verdict.big_upgrade') };
    case 'upgrade':
      return { tone: 'success', label: t('upg.verdict.upgrade') };
    case 'sidegrade':
      return { tone: 'info', label: t('upg.verdict.sidegrade') };
    case 'uncertain':
      return { tone: 'neutral', label: t('upg.verdict.uncertain') };
    case 'very_low':
      return { tone: 'error', label: t('shop.verdict.very_low') };
    case 'low':
    case 'underpriced':
      return { tone: 'danger', label: t('shop.verdict.low') };
    case 'fair':
      return { tone: 'success', label: t('shop.verdict.fair') };
    case 'high':
      return { tone: 'warning', label: t('shop.verdict.high') };
    case 'very_high':
    case 'overpriced':
      return { tone: 'error', label: t('shop.verdict.very_high') };
    case 'stale':
      return { tone: 'warning', label: t('shop.verdict.stale') };
    case 'pending':
      return { tone: 'neutral', label: t('shop.verdict.pending') };
    case 'safe':
      return { tone: 'success', label: t('dash.asc.verdict.safe') };
    case 'caution':
    case 'warn':
      return { tone: 'warning', label: t('dash.asc.verdict.caution') };
    case 'danger':
    case 'critical':
      return { tone: 'error', label: t('dash.asc.verdict.danger') };
    case 'gold':
      return { tone: 'gold', label: 'GOLD' };
    case 'blue':
    case 'check':
      return { tone: 'info', label: 'BLUE' };
    case 'dim':
    case 'vendor':
      return { tone: 'neutral', label: 'DIM' };
    case 'good':
      return { tone: 'success', label: 'GOOD' };
    default:
      return { tone: 'neutral', label: raw.toUpperCase() };
  }
}

/** Semantic verdict pill supporting item grading, shop audits, upgrades, trials, and triage tiers. */
export function VerdictPill({ verdict, label, tone, className = '' }: VerdictPillProps) {
  const resolved = resolveVerdictMeta(verdict);
  const cls = TONE_CLASSES[tone ?? resolved.tone];

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded border text-[10px] font-bold tracking-wide whitespace-nowrap ${cls} ${className}`.trim()}
    >
      {label ?? resolved.label}
    </span>
  );
}
