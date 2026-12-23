import { describe, expect, it } from 'vitest';
import matcherGolden from '../../../tests/golden/matcher_golden.json';
import { computeComparisonBounds } from '@/lib/comparators';

describe('computeComparisonBounds', () => {
  it('matches every comparison_bounds entry in tests/golden/matcher_golden.json', () => {
    expect(matcherGolden.comparison_bounds.length).toBeGreaterThan(0);

    for (const entry of matcherGolden.comparison_bounds) {
      const actual = computeComparisonBounds(
        entry.val,
        entry.lt,
        entry.eq,
        entry.gt,
        entry.is_float,
      );
      expect(actual, JSON.stringify(entry)).toEqual({
        min: entry.min,
        max: entry.max,
        prefix: entry.prefix,
      });
    }
  });

  it('handles 8.5 float strict bounds and zero normalization', () => {
    expect(computeComparisonBounds(8.5, true, false, false, true)).toEqual({
      min: null,
      max: 8.4,
      prefix: '<',
    });
    expect(computeComparisonBounds(8.5, false, false, true, true)).toEqual({
      min: 8.6,
      max: null,
      prefix: '>',
    });
    expect(computeComparisonBounds(-0.0, false, true, false, false)).toEqual({
      min: 0,
      max: 0,
      prefix: '=',
    });
  });
});
