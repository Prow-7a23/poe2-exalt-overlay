//! Base and unique PoECDN icon resolver mirroring `poe2_exalt_overlay/icon_resolver.py`.

use crate::data_loader::load_data_json_string;
use crate::models::ParsedItem;
use base64::Engine;
use once_cell::sync::Lazy;
use regex::Regex;
use serde::Deserialize;
use std::collections::HashMap;
use std::path::Path;

static WS_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+").unwrap());
static PUNCT_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"['’`]+").unwrap());
static POECDN_B64_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"/gen/image/([A-Za-z0-9_+=-]+)/").unwrap());

pub fn normalize_icon_key(text: &str) -> String {
    let s = text.trim().to_lowercase();
    if s.is_empty() {
        return String::new();
    }
    let no_punct = PUNCT_RE.replace_all(&s, "");
    WS_RE.replace_all(&no_punct, " ").into_owned()
}

pub fn normalize_icon_url_with_base(url: &str, default_origin: &str) -> String {
    let raw = url.trim();
    if raw.is_empty() {
        return String::new();
    }
    let full = if raw.starts_with("//") {
        format!("https:{raw}")
    } else if raw.starts_with("/poe2/items/") {
        format!("https://assets.poe.ninja{raw}")
    } else if raw.starts_with("/gen/image/") {
        format!("https://web.poecdn.com{raw}")
    } else if raw.starts_with('/') {
        let base = default_origin.trim_end_matches('/');
        format!("{base}{raw}")
    } else {
        raw.to_string()
    };
    if full.starts_with("https://") || full.starts_with("http://") {
        full
    } else {
        String::new()
    }
}

pub fn normalize_icon_url(url: &str) -> String {
    normalize_icon_url_with_base(url, "https://web.poecdn.com")
}

pub fn looks_like_unique_icon_url(url: &str) -> bool {
    let low = url.to_lowercase();
    if low.contains("/uniques/") || low.contains("/unique/") || low.contains("uniquecharm") {
        return true;
    }
    if let Some(caps) = POECDN_B64_RE.captures(url) {
        let mut b64 = caps[1].to_string();
        while b64.len() % 4 != 0 {
            b64.push('=');
        }
        if let Ok(bytes) = base64::engine::general_purpose::STANDARD.decode(&b64) {
            let decoded = String::from_utf8_lossy(&bytes).to_lowercase();
            if decoded.contains("/uniques/")
                || decoded.contains("/unique/")
                || decoded.contains("uniquecharm")
            {
                return true;
            }
        }
    }
    false
}

#[derive(Deserialize)]
struct BundledIconCatalog {
    #[serde(default)]
    uniques: HashMap<String, String>,
    #[serde(default)]
    bases: HashMap<String, String>,
}

#[derive(Debug, Default)]
pub struct BaseIconResolver {
    uniques: HashMap<String, String>,
    bases: HashMap<String, String>,
    bundled_uniques: HashMap<String, String>,
    bundled_bases: HashMap<String, String>,
}

impl BaseIconResolver {
    pub fn load(hot_data_dir: Option<&Path>) -> Self {
        let mut resolver = Self::default();
        if let Ok(raw) = load_data_json_string("base_icons.json", hot_data_dir) {
            if let Ok(cat) = serde_json::from_str::<BundledIconCatalog>(&raw) {
                for (k, v) in cat.uniques {
                    let nk = normalize_icon_key(&k);
                    let nv = normalize_icon_url(&v);
                    if !nk.is_empty() && !nv.is_empty() {
                        resolver.bundled_uniques.insert(nk, nv);
                    }
                }
                for (k, v) in cat.bases {
                    let nk = normalize_icon_key(&k);
                    let nv = normalize_icon_url(&v);
                    if !nk.is_empty() && !nv.is_empty() {
                        resolver.bundled_bases.insert(nk, nv);
                    }
                }
            }
        }
        resolver
    }

    pub fn resolve(&self, item: &ParsedItem) -> String {
        if !item.icon_url.is_empty() {
            let direct = normalize_icon_url(&item.icon_url);
            if !direct.is_empty() {
                return direct;
            }
        }
        let is_unique = item.rarity.eq_ignore_ascii_case("unique");
        if is_unique && !item.name.is_empty() {
            let nk = normalize_icon_key(&item.name);
            if let Some(u) = self
                .uniques
                .get(&nk)
                .or_else(|| self.bundled_uniques.get(&nk))
            {
                return u.clone();
            }
        }
        if !item.base_type.is_empty() {
            let bk = normalize_icon_key(&item.base_type);
            if let Some(u) = self.bases.get(&bk).or_else(|| self.bundled_bases.get(&bk)) {
                return u.clone();
            }
        }
        if !item.name.is_empty() {
            let nk = normalize_icon_key(&item.name);
            if let Some(u) = self.bases.get(&nk).or_else(|| self.bundled_bases.get(&nk)) {
                return u.clone();
            }
        }
        String::new()
    }

    pub fn record(&mut self, item: &ParsedItem) {
        let nv = normalize_icon_url(&item.icon_url);
        if nv.is_empty() {
            return;
        }
        if item.rarity.eq_ignore_ascii_case("unique") && !item.name.is_empty() {
            self.uniques.insert(normalize_icon_key(&item.name), nv);
        } else if !item.base_type.is_empty() && !looks_like_unique_icon_url(&nv) {
            self.bases.insert(normalize_icon_key(&item.base_type), nv);
        }
    }

    pub fn bundled_counts(&self) -> (usize, usize) {
        (self.bundled_uniques.len(), self.bundled_bases.len())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_bundled_icon_catalog_and_resolves() {
        let res = BaseIconResolver::load(None);
        let (u_cnt, b_cnt) = res.bundled_counts();
        assert!(u_cnt > 100 && b_cnt > 100);
        let item = ParsedItem {
            rarity: "Unique".into(),
            name: "Agnar".into(),
            base_type: "Vampiric Longsword".into(),
            ..Default::default()
        };
        let _ = res.resolve(&item);
        assert_eq!(normalize_icon_key("Painter's Servant"), "painters servant");
    }

    #[test]
    fn normalizes_icon_urls_with_expected_origins() {
        assert_eq!(
            normalize_icon_url_with_base(
                "//cdn.poe2db.tw/image/Art/foo.webp",
                "https://web.poecdn.com"
            ),
            "https://cdn.poe2db.tw/image/Art/foo.webp"
        );
        assert_eq!(
            normalize_icon_url_with_base(
                "/poe2/items/stackablecurrency/currencyaddmodtorare.webp",
                "https://web.poecdn.com"
            ),
            "https://assets.poe.ninja/poe2/items/stackablecurrency/currencyaddmodtorare.webp"
        );
        assert_eq!(
            normalize_icon_url_with_base("/gen/image/abc123/Item.png", "https://assets.poe.ninja"),
            "https://web.poecdn.com/gen/image/abc123/Item.png"
        );
        assert_eq!(
            normalize_icon_url_with_base("/image/Art/Currency/Exalt.webp", "https://cdn.poe2db.tw"),
            "https://cdn.poe2db.tw/image/Art/Currency/Exalt.webp"
        );
        assert_eq!(
            normalize_icon_url_with_base("javascript:alert(1)", "https://web.poecdn.com"),
            ""
        );
    }
}
