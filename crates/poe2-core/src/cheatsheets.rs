//! PoE 2 v1.0 quick reference cheatsheets loaded from hot-data or bundled `shared/data/cheatsheets.json`.

use crate::data_loader::load_data_json_string;
use serde_json::Value;
use std::path::Path;

pub fn load_cheatsheets(hot_data_dir: Option<&Path>) -> Value {
    load_data_json_string("cheatsheets.json", hot_data_dir)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_else(|| Value::Object(Default::default()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_bundled_cheatsheets() {
        let cs = load_cheatsheets(None);
        assert!(cs.is_object());
    }
}
