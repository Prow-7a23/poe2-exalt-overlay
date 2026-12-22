//! 7-day sparkline price history reconstruction.
//!
//! Exact port of v1.47.0 `poe2_exalt_overlay/ui/sparkline.py:reconstruct_price_history`.

/// Convert poe.ninja / poe2db 7-day sparkline points into an Exalted Orb price series.
///
/// `poe.ninja` typically returns relative percentage-change points anchored near `0`
/// (e.g. `[0.0, -8.5, 12.0, ...]`). In that mode the historical series is reconstructed
/// so that the last point equals `current_exalted`. Positive absolute series are scaled
/// linearly so the final point matches `current_exalted`.
pub fn reconstruct_price_history(
    sparkline: &[Option<f64>],
    current_exalted: f64,
    change_7d: Option<f64>,
) -> Vec<f64> {
    let pts: Vec<f64> = sparkline.iter().copied().flatten().collect();
    if pts.len() < 2 {
        return Vec::new();
    }
    if !current_exalted.is_finite() || current_exalted <= 0.0 {
        return pts;
    }

    let first = pts[0];
    let last = pts[pts.len() - 1];
    let looks_like_pct = first.abs() < 0.01
        || pts.iter().any(|&p| p < 0.0)
        || change_7d.is_some_and(|chg| (last - chg).abs() <= 1.5);

    if looks_like_pct {
        let end_mult = 1.0 + last / 100.0;
        if end_mult > 0.05 {
            let base = current_exalted / end_mult;
            return pts
                .into_iter()
                .map(|p| (base * (1.0 + p / 100.0)).max(0.0))
                .collect();
        }
        // Guard against division by near-zero on extreme crashes.
        return pts
            .into_iter()
            .map(|p| (current_exalted * (1.0 + (p - last) / 100.0)).max(0.0))
            .collect();
    }

    if last > 0.0 {
        let scale = current_exalted / last;
        return pts.into_iter().map(|p| (p * scale).max(0.0)).collect();
    }
    pts
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn handles_short_and_none_series() {
        assert!(reconstruct_price_history(&[], 100.0, None).is_empty());
        assert!(reconstruct_price_history(&[Some(1.0)], 100.0, None).is_empty());
        assert!(reconstruct_price_history(&[Some(1.0), None], 100.0, None).is_empty());
    }

    #[test]
    fn returns_raw_pts_when_current_non_positive() {
        let raw = vec![Some(1.0), None, Some(2.0), Some(3.0)];
        assert_eq!(
            reconstruct_price_history(&raw, 0.0, None),
            vec![1.0, 2.0, 3.0]
        );
        assert_eq!(
            reconstruct_price_history(&raw, -5.0, None),
            vec![1.0, 2.0, 3.0]
        );
    }

    #[test]
    fn reconstructs_pct_series_and_extreme_crash() {
        let pts = vec![
            Some(0.0),
            Some(-6.2),
            Some(1.5),
            Some(5.8),
            Some(12.4),
            Some(15.1),
            Some(18.5),
        ];
        let out = reconstruct_price_history(&pts, 145.0, Some(18.5));
        assert_eq!(out.len(), 7);
        assert!((out[6] - 145.0).abs() < 1e-12);
        assert!((out[0] - 145.0 / 1.185).abs() < 1e-12);

        // Extreme drop (> 95% crash) hits fallback branch.
        let crash = vec![Some(0.0), Some(-50.0), Some(-98.0)];
        let crash_out = reconstruct_price_history(&crash, 10.0, Some(-98.0));
        assert_eq!(crash_out.len(), 3);
        assert!((crash_out[2] - 10.0).abs() < 1e-12);
        assert!(crash_out.iter().all(|&v| v >= 0.0));
    }

    #[test]
    fn scales_positive_absolute_series() {
        let pts = vec![Some(1.0), Some(11.0), Some(21.0)];
        let out = reconstruct_price_history(&pts, 42.0, Some(12.0));
        assert_eq!(out, vec![2.0, 22.0, 42.0]);
    }
}
