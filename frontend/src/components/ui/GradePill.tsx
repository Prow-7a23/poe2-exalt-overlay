import { t } from '@/i18n';

export type ItemGradeTier = 'S' | 'A' | 'B' | 'C' | 'TRASH' | string;

export interface GradePillProps {
  grade: ItemGradeTier;
  compact?: boolean;
  score?: number | null;
  className?: string;
}

function gradeStyle(grade: string): { cls: string; label: string } {
  const norm = grade.trim().toUpperCase();
  switch (norm) {
    case 'S':
      return {
        cls: 'bg-grade-s-bg border-border-gold-bright text-grade-s-text',
        label: t('overlay.grade.s_tier'),
      };
    case 'A':
      return {
        cls: 'bg-status-success-bg border-status-success-border text-status-success-bright',
        label: t('overlay.grade.a_tier'),
      };
    case 'B':
      return {
        cls: 'bg-status-info-bg border-status-info text-status-info-text',
        label: t('overlay.grade.b_tier'),
      };
    case 'TRASH':
      return {
        cls: 'bg-grade-trash-bg border-grade-trash-border text-grade-trash-text',
        label: t('overlay.grade.trash'),
      };
    case 'C':
    default:
      return {
        cls: 'bg-grade-c-bg border-grade-c-border text-grade-c-text',
        label: t('overlay.grade.c_tier'),
      };
  }
}

/** Displays an item tier grade badge (`S` / `A` / `B` / `C` / `TRASH`). */
export function GradePill({ grade, compact = false, score = null, className = '' }: GradePillProps) {
  const norm = grade.trim().toUpperCase() || 'C';
  const { cls, label } = gradeStyle(norm);

  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-bold tracking-wide whitespace-nowrap tabular-nums ${cls} ${className}`.trim()}
    >
      <span>{compact ? norm : label}</span>
      {score !== null && score !== undefined && Number.isFinite(score) ? (
        <span className="opacity-80">{Math.round(score)}</span>
      ) : null}
    </span>
  );
}
