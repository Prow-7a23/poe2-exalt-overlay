//! Shared TR/EN/ZH localization catalog loaded from `shared/locales/{tr,en,zh}.json`.

use crate::config::normalize_language_code;
use once_cell::sync::Lazy;
use regex::Regex;
use std::collections::HashMap;
use std::sync::RwLock;

static TR_MAP: Lazy<HashMap<String, String>> = Lazy::new(|| {
    serde_json::from_str(include_str!("../../../shared/locales/tr.json")).expect("valid tr.json")
});
static EN_MAP: Lazy<HashMap<String, String>> = Lazy::new(|| {
    serde_json::from_str(include_str!("../../../shared/locales/en.json")).expect("valid en.json")
});
static ZH_MAP: Lazy<HashMap<String, String>> = Lazy::new(|| {
    serde_json::from_str(include_str!("../../../shared/locales/zh.json")).expect("valid zh.json")
});

static CURRENT_LANG: Lazy<RwLock<&'static str>> = Lazy::new(|| RwLock::new("tr"));
static PLACEHOLDER_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::([^}]*))?\}").unwrap());

pub fn set_language(lang: &str) -> &'static str {
    let norm = normalize_language_code(lang);
    if let Ok(mut guard) = CURRENT_LANG.write() {
        *guard = norm;
    }
    norm
}

pub fn get_language() -> &'static str {
    CURRENT_LANG.read().map(|g| *g).unwrap_or("tr")
}

pub fn catalog_for(lang: &str) -> &'static HashMap<String, String> {
    match normalize_language_code(lang) {
        "en" => &EN_MAP,
        "zh" => &ZH_MAP,
        _ => &TR_MAP,
    }
}

pub fn t(key: &str) -> String {
    t_lang(key, get_language(), &[])
}

pub fn t_args(key: &str, args: &[(&str, &str)]) -> String {
    t_lang(key, get_language(), args)
}

pub fn t_lang(key: &str, lang: &str, args: &[(&str, &str)]) -> String {
    let tmpl = catalog_for(lang)
        .get(key)
        .or_else(|| EN_MAP.get(key))
        .or_else(|| TR_MAP.get(key))
        .map(String::as_str)
        .unwrap_or(key);
    if args.is_empty() {
        return tmpl.to_string();
    }
    format_python_template(tmpl, args)
}

/// Format `{name}` and `{name:.Nf}` / `{name:,.Nf}` templates compatibly with Python `str.format`.
pub fn format_python_template(tmpl: &str, args: &[(&str, &str)]) -> String {
    let map: HashMap<&str, &str> = args.iter().copied().collect();
    PLACEHOLDER_RE
        .replace_all(tmpl, |caps: &regex::Captures<'_>| {
            let name = &caps[1];
            let Some(raw_val) = map.get(name) else {
                return caps[0].to_string();
            };
            let Some(spec_m) = caps.get(2) else {
                return (*raw_val).to_string();
            };
            let spec = spec_m.as_str();
            if let Ok(num) = raw_val.parse::<f64>() {
                let with_comma = spec.contains(',');
                let prec = spec.split('.').nth(1).and_then(|rest| {
                    rest.trim_end_matches(|c: char| !c.is_ascii_digit())
                        .parse::<usize>()
                        .ok()
                });
                if let Some(p) = prec {
                    let s = format!("{num:.p$}");
                    if with_comma {
                        return add_thousands_commas(&s);
                    }
                    return s;
                }
                if with_comma {
                    return add_thousands_commas(&format!("{num:.0}"));
                }
            }
            (*raw_val).to_string()
        })
        .into_owned()
}

fn add_thousands_commas(num_str: &str) -> String {
    let (sign, rest) = if let Some(stripped) = num_str.strip_prefix('-') {
        ("-", stripped)
    } else {
        ("", num_str)
    };
    let mut parts = rest.splitn(2, '.');
    let int_part = parts.next().unwrap_or("");
    let frac_part = parts.next();
    let mut out = String::with_capacity(num_str.len() + 4);
    for (i, ch) in int_part.chars().enumerate() {
        if i > 0 && (int_part.len() - i).is_multiple_of(3) {
            out.push(',');
        }
        out.push(ch);
    }
    match frac_part {
        Some(f) => format!("{sign}{out}.{f}"),
        None => format!("{sign}{out}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_three_locale_catalogs_have_exact_parity() {
        assert_eq!(TR_MAP.len(), EN_MAP.len());
        assert_eq!(TR_MAP.len(), ZH_MAP.len());
        assert!(TR_MAP.len() >= 1500);
        for k in TR_MAP.keys() {
            assert!(EN_MAP.contains_key(k), "missing EN key {k}");
            assert!(ZH_MAP.contains_key(k), "missing ZH key {k}");
        }
    }

    #[test]
    fn format_python_specs_work() {
        assert_eq!(
            format_python_template(
                "Gain: +{pct:.1f}% ({vol:,.0f})",
                &[("pct", "12.345"), ("vol", "1234567")]
            ),
            "Gain: +12.3% (1,234,567)"
        );
        assert_eq!(
            t_lang("app.tray.toggle_dash", "tr", &[("hotkey", "F9")]),
            "Kontrol Panelini Aç / Gizle (F9)"
        );
    }
}
