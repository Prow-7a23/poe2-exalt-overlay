//! Text normalization (Turkish İ/I/ı folding) and Python-compatible banker rounding helpers.

/// Turkish-aware lowercase folding matching v1.47 `client_log.py` and `tr_item_normalizer.py`:
/// `'İ' -> 'i'`, `'I' -> 'ı'`, strip combining dot above (`\u{0307}`), then lowercase.
pub fn tr_lower(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for ch in input.chars() {
        match ch {
            'İ' => out.push('i'),
            'I' => out.push('ı'),
            '\u{0307}' => {}
            other => {
                for lc in other.to_lowercase() {
                    if lc != '\u{0307}' {
                        out.push(lc);
                    }
                }
            }
        }
    }
    out
}

/// Python-compatible round-half-to-even (IEEE 754 banker's rounding).
pub fn round_py(val: f64, digits: i32) -> f64 {
    if !val.is_finite() {
        return val;
    }
    if digits == 0 {
        return val.round_ties_even();
    }
    let factor = 10_f64.powi(digits);
    if !factor.is_finite() || factor == 0.0 {
        return val;
    }
    (val * factor).round_ties_even() / factor
}

/// Collapse runs of ASCII/Unicode whitespace into single spaces and trim.
pub fn collapse_ws(input: &str) -> String {
    input.split_whitespace().collect::<Vec<_>>().join(" ")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tr_lower_handles_dotted_and_dotless_i() {
        assert_eq!(tr_lower("SIĞINAK"), "sığınak");
        assert_eq!(tr_lower("İSTANBUL"), "istanbul");
        assert_eq!(tr_lower("IŞIK"), "ışık");
        assert_eq!(tr_lower("Sığınağa"), "sığınağa");
    }

    #[test]
    fn round_py_uses_ties_even() {
        assert_eq!(round_py(2.5, 0), 2.0);
        assert_eq!(round_py(3.5, 0), 4.0);
        assert_eq!(round_py(1.25, 1), 1.2);
        assert_eq!(round_py(1.35, 1), 1.4);
        assert_eq!(round_py(10.045, 2), 10.04);
    }
}
