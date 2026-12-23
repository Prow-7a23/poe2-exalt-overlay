//! Chat command formatting, sanitization, and quick-reply preset helpers.

/// Maximum character length allowed for PoE 2 chat commands and quick replies,
/// matching `poe2_exalt_overlay/win_hook.py:MAX_QUICK_REPLY_LEN`.
pub const MAX_CHAT_MESSAGE_LEN: usize = 250;

/// Maximum number of stored quick-reply presets, matching `poe2_exalt_overlay/config.py`.
pub const MAX_QUICK_REPLY_PRESETS: usize = 24;

/// Default quick-reply chips matching `poe2_exalt_overlay/config.py` and `poe2-core`.
pub const DEFAULT_QUICK_REPLIES: &[&str] = &[
    "/remaining",
    "/passives",
    "/dnd",
    "1 min in map",
    "ty gl!",
    "sold, sry",
];

/// Sanitize a chat message for single-line clipboard paste into PoE 2.
///
/// - Replaces CR, LF, TAB, and Unicode line/paragraph separators with spaces.
/// - Strips all remaining ASCII/Unicode control characters (`\0`, ESC, DEL, C1 controls).
/// - Collapses runs of whitespace into single spaces and trims ends.
/// - Truncates cleanly on a UTF-8 scalar boundary to [`MAX_CHAT_MESSAGE_LEN`] chars.
pub fn sanitize_chat_message(input: &str) -> String {
    sanitize_chat_message_with_limit(input, MAX_CHAT_MESSAGE_LEN)
}

/// Sanitize a chat message with a caller-specified maximum Unicode scalar length.
pub fn sanitize_chat_message_with_limit(input: &str, max_chars: usize) -> String {
    if max_chars == 0 {
        return String::new();
    }
    let mut normalized = String::with_capacity(input.len());
    for ch in input.chars() {
        match ch {
            '\r' | '\n' | '\t' | '\u{000B}' | '\u{000C}' | '\u{0085}' | '\u{2028}' | '\u{2029}' => {
                normalized.push(' ');
            }
            c if c.is_control() => {}
            c => normalized.push(c),
        }
    }

    let collapsed = poe2_core::text::collapse_ws(&normalized);
    if collapsed.chars().count() <= max_chars {
        return collapsed;
    }
    collapsed
        .chars()
        .take(max_chars)
        .collect::<String>()
        .trim_end()
        .to_string()
}

/// Return the PoE 2 `/hideout` slash command.
pub fn format_hideout_command() -> &'static str {
    "/hideout"
}

/// Return the canonical world-map command label (`"/worldmap"`).
///
/// Note: PoE 2 has no official `/town` chat command; when already inside a hideout,
/// `send_hideout_or_return(true)` sends the `U` key (`VK_U = 0x55`) directly to open
/// the World Map, matching v1.47 `poe2_exalt_overlay/ui/app.py`.
pub fn format_worldmap_command() -> &'static str {
    "/worldmap"
}

/// Format a PoE 2 whisper command (`@<target> <message>`), sanitizing both inputs and
/// enforcing [`MAX_CHAT_MESSAGE_LEN`]. Returns an empty string if either part is empty.
pub fn format_whisper_command(target: &str, message: &str) -> String {
    let clean_target = sanitize_chat_message(target);
    let clean_target = clean_target.trim_start_matches('@').trim();
    if clean_target.is_empty() {
        return String::new();
    }
    let prefix = format!("@{clean_target} ");
    let prefix_len = prefix.chars().count();
    if prefix_len >= MAX_CHAT_MESSAGE_LEN {
        return String::new();
    }
    let max_msg_len = MAX_CHAT_MESSAGE_LEN - prefix_len;
    let clean_msg = sanitize_chat_message_with_limit(message, max_msg_len);
    if clean_msg.is_empty() {
        return String::new();
    }
    format!("{prefix}{clean_msg}")
}

/// Return the default quick-reply preset list as owned `String`s.
pub fn default_quick_replies() -> Vec<String> {
    DEFAULT_QUICK_REPLIES
        .iter()
        .map(|s| (*s).to_string())
        .collect()
}

/// Validate a quick-reply preset matching `win_hook.py:send_quick_reply_preset`.
///
/// Rejects empty/whitespace strings and strings exceeding [`MAX_CHAT_MESSAGE_LEN`] chars
/// after line-break/control stripping (rather than silently truncating).
pub fn validate_quick_reply_preset(text: &str) -> Option<String> {
    let cleaned = sanitize_chat_message_with_limit(text, usize::MAX);
    if cleaned.is_empty() || cleaned.chars().count() > MAX_CHAT_MESSAGE_LEN {
        return None;
    }
    Some(cleaned)
}

/// Sanitize and cap a list of quick-reply presets matching `poe2_exalt_overlay/config.py`.
pub fn sanitize_quick_replies(presets: &[String]) -> Vec<String> {
    presets
        .iter()
        .filter_map(|raw| {
            let cleaned = sanitize_chat_message(raw);
            if cleaned.is_empty() {
                None
            } else {
                Some(cleaned)
            }
        })
        .take(MAX_QUICK_REPLY_PRESETS)
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitize_strips_crlf_and_control_chars() {
        assert_eq!(
            sanitize_chat_message("hello\r\nworld\x00\x07!"),
            "hello world!"
        );
        assert_eq!(
            sanitize_chat_message("\r\n/hideout\r\n/exit\n\u{001B}[31m"),
            "/hideout /exit [31m"
        );
        assert_eq!(sanitize_chat_message("   \t\r\n\x00\x7f  "), "");
        assert_eq!(
            sanitize_chat_message("line1\u{2028}line2\u{2029}line3"),
            "line1 line2 line3"
        );
    }

    #[test]
    fn sanitize_truncates_utf8_safely() {
        let long = "ş".repeat(300);
        let cleaned = sanitize_chat_message(&long);
        assert_eq!(cleaned.chars().count(), MAX_CHAT_MESSAGE_LEN);
        assert!(cleaned.chars().all(|c| c == 'ş'));
    }

    #[test]
    fn sanitize_trims_trailing_space_after_truncation() {
        let mut s = "a".repeat(MAX_CHAT_MESSAGE_LEN - 1);
        s.push_str("   extra");
        let cleaned = sanitize_chat_message(&s);
        assert_eq!(cleaned.chars().count(), MAX_CHAT_MESSAGE_LEN - 1);
        assert!(!cleaned.ends_with(' '));
    }

    #[test]
    fn command_formatters_and_presets() {
        assert_eq!(format_hideout_command(), "/hideout");
        assert_eq!(format_worldmap_command(), "/worldmap");
        assert_eq!(
            format_whisper_command("@SellerName", "wtb bow\r\npls"),
            "@SellerName wtb bow pls"
        );
        assert_eq!(
            format_whisper_command("SellerName", "ty gl!"),
            "@SellerName ty gl!"
        );
        assert_eq!(format_whisper_command("", "hi"), "");
        assert_eq!(format_whisper_command("Seller", "\r\n\x00"), "");

        let long_whisper = format_whisper_command("Buyer", &"x".repeat(400));
        assert_eq!(long_whisper.chars().count(), MAX_CHAT_MESSAGE_LEN);
        assert!(long_whisper.starts_with("@Buyer "));

        assert_eq!(default_quick_replies().len(), 6);
        assert_eq!(
            validate_quick_reply_preset(&"a".repeat(MAX_CHAT_MESSAGE_LEN + 1)),
            None
        );
        assert_eq!(validate_quick_reply_preset("   \n\t "), None);
        assert_eq!(
            validate_quick_reply_preset("ty\ngl!"),
            Some("ty gl!".to_string())
        );

        let many: Vec<String> = (0..40).map(|i| format!("msg {i}")).collect();
        assert_eq!(sanitize_quick_replies(&many).len(), MAX_QUICK_REPLY_PRESETS);
    }
}
