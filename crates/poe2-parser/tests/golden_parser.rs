//! Golden parity integration tests against `tests/golden/parser_golden.json`.

use poe2_core::models::{ModOrigin, ParsedItem};
use poe2_parser::{
    detect_poe2_item_lang, is_poe2_item_text, loaded_client_map_count,
    normalize_poe2_clipboard_text, parse_item_text, parse_trade_api_item,
    reset_base_item_class_cache, reset_client_map_caches,
};
use serde_json::{json, Value};
use std::path::PathBuf;

fn load_golden_json() -> Value {
    let path =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../tests/golden/parser_golden.json");
    let text = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("Failed to read golden fixture {}: {e}", path.display()));
    serde_json::from_str(&text).expect("valid parser_golden.json")
}

#[test]
fn golden_parser_parity_and_lazy_loading() {
    // 1. Verify lazy loading starts with 0 non-EN maps loaded and EN never triggers disk load.
    reset_client_map_caches();
    reset_base_item_class_cache();
    assert_eq!(
        loaded_client_map_count(),
        0,
        "expected 0 cached maps initially"
    );

    let golden = load_golden_json();
    let cases = golden["cases"].as_array().expect("cases array");
    let trade_cases = golden["trade_api_cases"]
        .as_array()
        .expect("trade_api_cases array");
    assert!(!cases.is_empty());
    assert!(!trade_cases.is_empty());

    // Run EN and unrecognized cases first and verify 0 non-EN maps get loaded.
    for case in cases {
        let id = case["id"].as_str().unwrap();
        let raw_text = case["raw_text"].as_str().unwrap();
        let expected_lang = case["detected_lang"].as_str();
        if matches!(expected_lang, Some("en") | None) {
            assert_eq!(
                detect_poe2_item_lang(raw_text),
                expected_lang,
                "case {id} lang"
            );
            assert_eq!(
                is_poe2_item_text(raw_text),
                case["is_poe2"].as_bool().unwrap(),
                "case {id} is_poe2"
            );
            assert_eq!(
                normalize_poe2_clipboard_text(raw_text),
                case["normalized_text"].as_str().unwrap(),
                "case {id} normalized_text"
            );
        }
    }
    assert_eq!(
        loaded_client_map_count(),
        0,
        "English and non-item inputs must not load any non-EN client maps"
    );

    // 2. Assert exact full-struct parity on ALL clipboard cases across all 11 languages.
    let mut non_en_langs_loaded = 0usize;
    for case in cases {
        let id = case["id"].as_str().unwrap();
        let raw_text = case["raw_text"].as_str().unwrap();
        let expected_lang = case["detected_lang"].as_str();
        let expected_is_poe2 = case["is_poe2"].as_bool().unwrap();
        let expected_norm = case["normalized_text"].as_str().unwrap();
        let expected_parsed: ParsedItem = serde_json::from_value(case["parsed"].clone())
            .unwrap_or_else(|e| panic!("case {id} invalid expected ParsedItem: {e}"));

        assert_eq!(
            detect_poe2_item_lang(raw_text),
            expected_lang,
            "case {id} detected_lang"
        );
        assert_eq!(
            is_poe2_item_text(raw_text),
            expected_is_poe2,
            "case {id} is_poe2"
        );

        let actual_norm = normalize_poe2_clipboard_text(raw_text);
        assert_eq!(
            actual_norm, expected_norm,
            "case {id} normalized_text mismatch"
        );

        if matches!(expected_lang, Some(l) if l != "en") {
            let count = loaded_client_map_count();
            assert!(
                count >= non_en_langs_loaded,
                "case {id}: cache count should grow lazily"
            );
            non_en_langs_loaded = count;
        }

        let actual_parsed =
            parse_item_text(raw_text).unwrap_or_else(|e| panic!("case {id} parse failed: {e}"));
        assert_eq!(
            actual_parsed, expected_parsed,
            "case {id} ParsedItem mismatch"
        );
    }
    assert_eq!(
        loaded_client_map_count(),
        9,
        "expected exactly the 9 detected non-EN client maps (fr case has space before colon)"
    );

    // 3. Reset clears all lazily loaded caches.
    reset_client_map_caches();
    assert_eq!(loaded_client_map_count(), 0);

    // 4. Assert exact full-struct parity on ALL trade API cases.
    for case in trade_cases {
        let id = case["id"].as_str().unwrap();
        let input = &case["input"];
        let listing = case.get("listing");
        let expected_parsed: ParsedItem = serde_json::from_value(case["parsed"].clone())
            .unwrap_or_else(|e| panic!("trade case {id} invalid expected ParsedItem: {e}"));

        let actual_parsed = parse_trade_api_item(input, listing);
        assert_eq!(
            actual_parsed, expected_parsed,
            "trade case {id} ParsedItem mismatch"
        );
    }
}

#[test]
fn edge_cases_flags_waystone_t15_gem_and_ultimatum() {
    let waystone_t15 = "\
Item Class: Waystones
Rarity: Rare
Grim Path
Waystone (Tier 15)
--------
Monster Level: 79
Revives Available: 2
Pack Size: +18% (augmented)
Waystone Drop Chance: +42% (augmented)
Magic Monsters: +25% (augmented)
Rare Monsters: +30% (augmented)
Item Rarity: +65% (augmented)
--------
Item Level: 81
--------
Mirrored
Sanctified
Corrupted";
    let parsed = parse_item_text(waystone_t15).unwrap();
    assert_eq!(parsed.waystone_tier, Some(15));
    assert_eq!(parsed.monster_level, Some(79));
    assert_eq!(parsed.waystone_revives, Some(2));
    assert_eq!(parsed.waystone_pack_size, Some(18));
    assert_eq!(parsed.waystone_drop_chance, Some(42));
    assert_eq!(parsed.waystone_magic_monsters, Some(25));
    assert_eq!(parsed.waystone_rare_monsters, Some(30));
    assert_eq!(parsed.waystone_rarity, Some(65));
    assert!(parsed.mirrored);
    assert!(parsed.sanctified);
    assert!(parsed.corrupted);

    let gem_text = "\
Item Class: Uncut Skill Gems
Rarity: Gem
Uncut Skill Gem (Level 18)
--------
Level: 18
Stack Size: 2/10";
    let gem = parse_item_text(gem_text).unwrap();
    assert_eq!(gem.gem_level, Some(18));
    assert_eq!(gem.stack_size, 2);
    assert_eq!(gem.max_stack, 10);

    let ultimatum_multiline = "\
Item Class: MiscMapItem
Rarity: Currency
Inscribed Ultimatum
--------
Area Level: 80
Number of Trials: 10
Requires Sacrifice:
1x Divine Orb
Reward:
2x Divine Orb
--------
Item Level: 80";
    let ult = parse_item_text(ultimatum_multiline).unwrap();
    assert_eq!(ult.item_class, "Inscribed Ultimatum");
    assert_eq!(ult.area_level, Some(80));
    assert_eq!(ult.num_trials, Some(10));
    assert_eq!(ult.ultimatum_sacrifice, "1x Divine Orb");
    assert_eq!(ult.ultimatum_reward, "2x Divine Orb");
}

#[test]
fn trade_api_extended_tiers_granted_skills_and_icon_fallback() {
    // Base64 of `[{"f":"Art/2DItems/Armours/Helmets/Helm1.dds"}]`
    let b64 = "W3siZiI6IkFydC8yREl0ZW1zL0FybW91cnMvSGVsbWV0cy9IZWxtMS5kZHMifV0=";
    let item_json = json!({
        "name": "Crown of Tests",
        "typeLine": "Unknown Custom Cap",
        "frameType": 2,
        "ilvl": 82,
        "icon": format!("/gen/image/{b64}/icon.png"),
        "w": 2,
        "h": 2,
        "sockets": [{}, {}],
        "desecrated": true,
        "properties": [
            { "name": "Quality", "values": [["+10%", 1]], "type": 6 },
            { "name": "Energy Shield", "values": [["120", 1]], "type": 18 }
        ],
        "requirements": [
            { "name": "Level", "values": [["70", 0]] },
            { "name": "Int", "values": [["110", 0]] }
        ],
        "explicitMods": ["+40% to Fire and Cold Resistances", "+25 to Strength and Intelligence"],
        "grantedSkills": [
            { "name": "Grants Skill", "values": [["14", 0], ["Blink", 0]] }
        ],
        "extended": {
            "mods": {
                "explicit": [
                    { "name": "of the Hearth", "tier": "S2" },
                    { "name": "of the Titan", "tier": "S3" }
                ]
            },
            "hashes": {
                "explicit": [
                    ["stat_a", [0]],
                    ["stat_b", [1]]
                ]
            }
        }
    });
    let listing_json = json!({
        "price": { "type": "~b/o", "amount": 5, "currency": "div" }
    });
    let parsed = parse_trade_api_item(&item_json, Some(&listing_json));
    assert_eq!(parsed.item_class, "Helmets");
    assert_eq!(
        parsed.icon_url,
        format!("https://web.poecdn.com/gen/image/{b64}/icon.png")
    );
    assert_eq!(parsed.grid_w, 2);
    assert_eq!(parsed.grid_h, 2);
    assert_eq!(parsed.rune_sockets, 2);
    assert!(parsed.unrevealed_desecrated);
    assert_eq!(parsed.listed_price, Some(5.0));
    assert_eq!(parsed.listed_currency, "divine");
    assert_eq!(parsed.listed_note_type, "b/o");
    assert_eq!(parsed.req_level, Some(70));
    assert_eq!(parsed.req_int, Some(110));
    assert_eq!(parsed.mods[0].tier, Some(2));
    assert_eq!(parsed.mods[0].affix_type.as_deref(), Some("suffix"));
    assert_eq!(parsed.mods[0].mod_name.as_deref(), Some("of the Hearth"));
    assert_eq!(parsed.mods[2].clean_text, "Grants Skill: Level 14 Blink");
    assert_eq!(parsed.mods[2].origin, ModOrigin::Implicit);
    assert_eq!(parsed.pseudo_totals.get("total_ele_res"), Some(&80.0));
    assert_eq!(parsed.pseudo_totals.get("total_all_res"), Some(&80.0));
    assert_eq!(parsed.pseudo_totals.get("total_attributes"), Some(&50.0));
}
