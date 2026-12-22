export type ComparisonPrefix = '' | '<' | '≤' | '=' | '≥' | '>';

export interface ComparisonBounds {
  min: number | null;
  max: number | null;
  prefix: ComparisonPrefix;
}

function roundHalfToEven(value: number, digits: number): number {
  const factor = 10 ** digits;
  const scaled = value * factor;
  const floorVal = Math.floor(scaled);
  const diff = scaled - floorVal;
  let rounded: number;
  if (Math.abs(diff - 0.5) < 1e-12) {
    rounded = floorVal % 2 === 0 ? floorVal : floorVal + 1;
  } else {
    rounded = Math.round(scaled);
  }
  const result = rounded / factor;
  return Object.is(result, -0) ? 0 : result;
}

/**
 * Exact TypeScript port of `poe2_exalt_overlay.ui.overlay_window.compute_comparison_bounds`.
 *
 * Converts (<, =, >) toggle states into inclusive PoE 2 Trade API min/max bounds:
 * - '<' only:      max = val - step (10 -> 9 for int, 12.5 -> 12.4 for float)
 * - '<' + '=':     max = val
 * - '=' only:      min = max = val
 * - '>' + '=':     min = val
 * - '>' only:      min = val + step (10 -> 11 for int, 12.5 -> 12.6 for float)
 * - none selected: min = max = null
 */
export function computeComparisonBounds(
  val: number,
  useLt: boolean,
  useEq: boolean,
  useGt: boolean,
  isFloat = false,
): ComparisonBounds {
  const step = isFloat ? 0.1 : 1.0;
  const digits = isFloat ? 1 : 0;
  const v = roundHalfToEven(Number(val), digits);

  if (useLt && useEq) {
    return { min: null, max: v, prefix: '≤' };
  }
  if (useLt) {
    return { min: null, max: roundHalfToEven(v - step, digits), prefix: '<' };
  }
  if (useGt && useEq) {
    return { min: v, max: null, prefix: '≥' };
  }
  if (useGt) {
    return { min: roundHalfToEven(v + step, digits), max: null, prefix: '>' };
  }
  if (useEq) {
    return { min: v, max: v, prefix: '=' };
  }
  return { min: null, max: null, prefix: '' };
}
