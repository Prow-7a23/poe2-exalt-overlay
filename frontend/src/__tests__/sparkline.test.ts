import { describe, expect, it } from 'vitest';
import economyGolden from '../../../tests/golden/economy_golden.json';
import { reconstructPriceHistory } from '@/lib/sparkline';

describe('reconstructPriceHistory', () => {
  it('matches sparkline_reconstruct in tests/golden/economy_golden.json', () => {
    // Exact input from scripts/v2_generate_golden.py:542
    const actual = reconstructPriceHistory(
      [0.0, -6.2, 1.5, 5.8, 12.4, 15.1, 18.5],
      145.0,
      18.5,
    );
    const expected = economyGolden.sparkline_reconstruct;

    expect(actual).toHaveLength(expected.length);
    for (let i = 0; i < expected.length; i += 1) {
      expect(actual[i]).toBeCloseTo(expected[i]!, 10);
    }
  });

  it('reconstructs upward, downward, and all-positive percentage curves', () => {
    const up = reconstructPriceHistory([0.0, -10.0, 5.0, 25.0], 50.0, 25.0);
    expect(up).toHaveLength(4);
    expect(up[0]).toBeCloseTo(40.0, 6);
    expect(up[up.length - 1]).toBeCloseTo(50.0, 6);

    const down = reconstructPriceHistory([0.0, -20.0, -40.0], 30.0, -40.0);
    expect(down[0]).toBeCloseTo(50.0, 6);
    expect(down[down.length - 1]).toBeCloseTo(30.0, 6);

    const allPositive = reconstructPriceHistory([3.3, 10.0, 22.5, 18.0, 12.28], 10.74, 12.28);
    expect(allPositive).toHaveLength(5);
    expect(allPositive[allPositive.length - 1]).toBeCloseTo(10.74, 6);
    expect(allPositive[0]!).toBeGreaterThan(9.5);
    expect(allPositive[0]!).toBeLessThan(10.2);
  });

  it('handles absolute scalable series, extreme drops, nulls, and short inputs', () => {
    expect(reconstructPriceHistory([1.0], 10.0)).toEqual([]);
    expect(reconstructPriceHistory([null, 5.0, undefined], 10.0)).toEqual([]);
    expect(reconstructPriceHistory([], 10.0)).toEqual([]);

    const scaled = reconstructPriceHistory([10, 20, 40], 100, null);
    expect(scaled).toEqual([25, 50, 100]);

    const crashed = reconstructPriceHistory([0, -50, -98], 10, -98);
    expect(crashed[crashed.length - 1]).toBeCloseTo(10, 6);
    expect(crashed[0]).toBeCloseTo(19.8, 6);

    expect(reconstructPriceHistory([2, 4, 6], 0, null)).toEqual([2, 4, 6]);
  });
});
