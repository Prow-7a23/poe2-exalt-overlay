/**
 * Exact TypeScript port of `poe2_exalt_overlay.ui.sparkline.reconstruct_price_history`.
 *
 * Converts poe.ninja / poe2db 7-day curve points (either relative % change series
 * or positive scalable series) into Exalted price history anchored at `currentExalted`.
 */
export function reconstructPriceHistory(
  sparkline: ReadonlyArray<number | null | undefined> | null | undefined,
  currentExalted: number,
  change7d: number | null = null,
): number[] {
  const pts: number[] = [];
  for (const v of sparkline ?? []) {
    if (v !== null && v !== undefined && Number.isFinite(Number(v))) {
      pts.push(Number(v));
    }
  }
  if (pts.length < 2) {
    return [];
  }

  const cur = Number(currentExalted || 0);
  if (!Number.isFinite(cur) || cur <= 0) {
    return pts;
  }

  const first = pts[0]!;
  const last = pts[pts.length - 1]!;
  const looksLikePct =
    Math.abs(first) < 0.01 ||
    pts.some((p) => p < 0) ||
    (change7d !== null && Math.abs(last - change7d) <= 1.5);

  if (looksLikePct) {
    const endMult = 1.0 + last / 100.0;
    if (endMult > 0.05) {
      const base = cur / endMult;
      return pts.map((p) => Math.max(0.0, base * (1.0 + p / 100.0)));
    }
    return pts.map((p) => Math.max(0.0, cur * (1.0 + (p - last) / 100.0)));
  }

  if (last > 0) {
    const scale = cur / last;
    return pts.map((p) => Math.max(0.0, p * scale));
  }
  return pts;
}
