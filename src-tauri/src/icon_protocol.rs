//! Custom `poe-icon://` URI scheme handler with strict canonical path-traversal guards.

use percent_encoding::percent_decode_str;
use std::path::{Component, Path, PathBuf};
use tauri::http::{header, Request, Response, StatusCode};

pub const ICON_SCHEME: &str = "poe-icon";

const ALLOWED_EXTENSIONS: &[&str] = &["png", "webp", "jpg", "jpeg", "svg", "ico"];

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum IconError {
    BadRequest(&'static str),
    Forbidden(&'static str),
    NotFound,
    Io(String),
}

impl IconError {
    pub fn status_code(&self) -> StatusCode {
        match self {
            Self::BadRequest(_) => StatusCode::BAD_REQUEST,
            Self::Forbidden(_) => StatusCode::FORBIDDEN,
            Self::NotFound => StatusCode::NOT_FOUND,
            Self::Io(_) => StatusCode::INTERNAL_SERVER_ERROR,
        }
    }

    pub fn message(&self) -> &str {
        match self {
            Self::BadRequest(msg) | Self::Forbidden(msg) => msg,
            Self::NotFound => "icon not found",
            Self::Io(msg) => msg.as_str(),
        }
    }
}

/// Returns the MIME content-type for an allow-listed image extension.
pub fn mime_type_for_extension(ext: &str) -> Option<&'static str> {
    match ext.to_ascii_lowercase().as_str() {
        "png" => Some("image/png"),
        "webp" => Some("image/webp"),
        "jpg" | "jpeg" => Some("image/jpeg"),
        "svg" => Some("image/svg+xml"),
        "ico" => Some("image/x-icon"),
        _ => None,
    }
}

/// Build the ordered list of allowed local icon root directories:
/// 1. `<hot_data_dir>/icons`
/// 2. `<cache_dir>/icons`
/// 3. Bundled resource `shared/data/icons` (when packaged)
/// 4. Dev fallback `poe2_core::data_loader::bundled_data_dir()/icons`
pub fn build_allowed_icon_roots(
    hot_data_dir: &Path,
    cache_dir: &Path,
    resource_dir: Option<&Path>,
) -> Vec<PathBuf> {
    let mut roots = Vec::with_capacity(7);
    roots.push(hot_data_dir.join("icons"));
    roots.push(cache_dir.join("icons"));
    if let Some(res) = resource_dir {
        roots.push(res.join("data").join("icons"));
        roots.push(res.join("shared").join("data").join("icons"));
        roots.push(res.join("_up_").join("shared").join("data").join("icons"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(exe_dir) = exe.parent() {
            roots.push(exe_dir.join("data").join("icons"));
        }
    }
    roots.push(poe2_core::data_loader::bundled_data_dir().join("icons"));
    roots
}

fn contains_forbidden_raw_chars(s: &str) -> bool {
    s.contains('\0') || s.contains('\\') || s.contains(':') || s.chars().any(|c| c.is_control())
}

fn validate_and_build_rel_path(raw: &str) -> Result<(PathBuf, &'static str), IconError> {
    if raw.is_empty() {
        return Err(IconError::BadRequest("empty icon path"));
    }
    if contains_forbidden_raw_chars(raw) {
        return Err(IconError::Forbidden("forbidden character in icon path"));
    }

    // Decode once and also verify a second decode does not reveal hidden traversal sequences.
    let decoded = percent_decode_str(raw)
        .decode_utf8()
        .map_err(|_| IconError::BadRequest("invalid UTF-8 in icon path"))?;
    let double_decoded = percent_decode_str(&decoded)
        .decode_utf8()
        .map_err(|_| IconError::BadRequest("invalid UTF-8 in icon path"))?;

    if contains_forbidden_raw_chars(&decoded) || contains_forbidden_raw_chars(&double_decoded) {
        return Err(IconError::Forbidden("forbidden character in icon path"));
    }

    if decoded.starts_with('/') || double_decoded.starts_with('/') {
        return Err(IconError::Forbidden("absolute icon path rejected"));
    }
    let trimmed: &str = decoded.as_ref();
    if trimmed.is_empty() {
        return Err(IconError::Forbidden("invalid icon path"));
    }

    // Reject traversal markers even when combined with nested segments or double-encoding.
    for check in [decoded.as_ref(), double_decoded.as_ref()] {
        for seg in check.split('/') {
            if seg == ".." || seg == "." {
                return Err(IconError::Forbidden("path traversal rejected"));
            }
        }
    }

    let mut rel = PathBuf::new();
    for segment in trimmed.split('/') {
        if segment.is_empty() {
            return Err(IconError::BadRequest("empty segment in icon path"));
        }
        let part = Path::new(segment);
        let mut comps = part.components();
        match (comps.next(), comps.next()) {
            (Some(Component::Normal(os_name)), None) => rel.push(os_name),
            _ => return Err(IconError::Forbidden("invalid path component")),
        }
    }

    let ext = rel
        .extension()
        .and_then(|e| e.to_str())
        .map(str::to_ascii_lowercase)
        .ok_or(IconError::Forbidden("missing file extension"))?;
    if !ALLOWED_EXTENSIONS.contains(&ext.as_str()) {
        return Err(IconError::Forbidden("disallowed file extension"));
    }
    let mime = mime_type_for_extension(&ext).ok_or(IconError::Forbidden("disallowed mime type"))?;
    Ok((rel, mime))
}

/// Extract a relative path string from a custom protocol URI's host and path.
///
/// Handles:
/// - `poe-icon://localhost/currency/divine.png` -> `currency/divine.png`
/// - `http://poe-icon.localhost/currency/divine.png` -> `currency/divine.png`
/// - `poe-icon://currency/divine.png` -> `currency/divine.png`
pub fn extract_uri_rel_path(host: Option<&str>, path: &str) -> Result<String, IconError> {
    let trimmed_path = path.strip_prefix('/').unwrap_or(path);
    match host {
        None | Some("") | Some("localhost") | Some("poe-icon.localhost") => {
            Ok(trimmed_path.to_string())
        }
        Some(h) => {
            if contains_forbidden_raw_chars(h) || h == ".." || h == "." || h.contains("..") {
                return Err(IconError::Forbidden("invalid host segment"));
            }
            if trimmed_path.is_empty() {
                Ok(h.to_string())
            } else {
                Ok(format!("{h}/{trimmed_path}"))
            }
        }
    }
}

/// Resolve and validate an icon request against canonicalized allowed roots.
pub fn resolve_icon_path(
    raw_rel_path: &str,
    allowed_roots: &[PathBuf],
) -> Result<(PathBuf, &'static str), IconError> {
    let (rel, mime) = validate_and_build_rel_path(raw_rel_path)?;

    for root in allowed_roots {
        let Ok(canon_root) = std::fs::canonicalize(root) else {
            continue;
        };
        let candidate = canon_root.join(&rel);
        let Ok(canon_file) = std::fs::canonicalize(&candidate) else {
            continue;
        };
        // Strict containment check after symlink resolution.
        if !canon_file.starts_with(&canon_root) {
            return Err(IconError::Forbidden("icon escapes allowed directory"));
        }
        if canon_file.is_file() {
            return Ok((canon_file, mime));
        }
    }

    Err(IconError::NotFound)
}

/// Serve a `poe-icon://` HTTP request from the configured allowed icon directories.
pub fn handle_icon_request(req: &Request<Vec<u8>>, allowed_roots: &[PathBuf]) -> Response<Vec<u8>> {
    let rel_raw = match extract_uri_rel_path(req.uri().host(), req.uri().path()) {
        Ok(r) => r,
        Err(err) => return error_response(err),
    };

    let (resolved, mime) = match resolve_icon_path(&rel_raw, allowed_roots) {
        Ok(pair) => pair,
        Err(err) => return error_response(err),
    };

    match std::fs::read(&resolved) {
        Ok(bytes) => {
            let mut builder = Response::builder()
                .status(StatusCode::OK)
                .header(header::CONTENT_TYPE, mime)
                .header(header::CACHE_CONTROL, "public, max-age=3600")
                .header(header::X_CONTENT_TYPE_OPTIONS, "nosniff");
            if mime == "image/svg+xml" {
                builder = builder.header(header::CONTENT_SECURITY_POLICY, "default-src 'none'");
            }
            builder
                .body(bytes)
                .unwrap_or_else(|_| error_response(IconError::Io("response build failed".into())))
        }
        Err(err) => error_response(IconError::Io(err.to_string())),
    }
}

fn error_response(err: IconError) -> Response<Vec<u8>> {
    Response::builder()
        .status(err.status_code())
        .header(header::CONTENT_TYPE, "text/plain; charset=utf-8")
        .header(header::X_CONTENT_TYPE_OPTIONS, "nosniff")
        .body(err.message().as_bytes().to_vec())
        .expect("valid error response")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_req(uri: &str) -> Request<Vec<u8>> {
        Request::builder().uri(uri).body(Vec::new()).unwrap()
    }

    #[test]
    fn serves_valid_icons_with_exact_mime_and_priority() {
        let hot = tempfile::tempdir().unwrap();
        let cache = tempfile::tempdir().unwrap();
        let bundled = tempfile::tempdir().unwrap();

        let sub = bundled.path().join("currency");
        std::fs::create_dir_all(&sub).unwrap();
        std::fs::write(sub.join("divine.png"), b"bundled-png").unwrap();
        std::fs::write(sub.join("exalt.webp"), b"webp-data").unwrap();
        std::fs::write(sub.join("badge.svg"), b"<svg/>").unwrap();
        std::fs::write(sub.join("art.jpg"), b"jpg-data").unwrap();
        std::fs::write(sub.join("app.ico"), b"ico-data").unwrap();

        let hot_sub = hot.path().join("currency");
        std::fs::create_dir_all(&hot_sub).unwrap();
        std::fs::write(hot_sub.join("divine.png"), b"hot-png").unwrap();

        let roots = vec![
            hot.path().to_path_buf(),
            cache.path().to_path_buf(),
            bundled.path().to_path_buf(),
        ];

        // Hot data overrides bundled.
        let resp = handle_icon_request(
            &make_req("poe-icon://localhost/currency/divine.png"),
            &roots,
        );
        assert_eq!(resp.status(), StatusCode::OK);
        assert_eq!(
            resp.headers().get(header::CONTENT_TYPE).unwrap(),
            "image/png"
        );
        assert_eq!(resp.body(), b"hot-png");

        // Windows-style synthetic host works.
        let resp_webp = handle_icon_request(
            &make_req("http://poe-icon.localhost/currency/exalt.webp"),
            &roots,
        );
        assert_eq!(resp_webp.status(), StatusCode::OK);
        assert_eq!(
            resp_webp.headers().get(header::CONTENT_TYPE).unwrap(),
            "image/webp"
        );
        assert_eq!(resp_webp.body(), b"webp-data");

        // SVG includes CSP hardening header.
        let resp_svg = handle_icon_request(&make_req("poe-icon://currency/badge.svg"), &roots);
        assert_eq!(resp_svg.status(), StatusCode::OK);
        assert_eq!(
            resp_svg.headers().get(header::CONTENT_TYPE).unwrap(),
            "image/svg+xml"
        );
        assert_eq!(
            resp_svg
                .headers()
                .get(header::CONTENT_SECURITY_POLICY)
                .unwrap(),
            "default-src 'none'"
        );

        let resp_jpg =
            handle_icon_request(&make_req("poe-icon://localhost/currency/art.jpg"), &roots);
        assert_eq!(
            resp_jpg.headers().get(header::CONTENT_TYPE).unwrap(),
            "image/jpeg"
        );

        let resp_ico =
            handle_icon_request(&make_req("poe-icon://localhost/currency/app.ico"), &roots);
        assert_eq!(
            resp_ico.headers().get(header::CONTENT_TYPE).unwrap(),
            "image/x-icon"
        );
    }

    #[test]
    fn rejects_traversal_backslashes_null_bytes_and_colons() {
        let base = tempfile::tempdir().unwrap();
        let icons = base.path().join("icons");
        std::fs::create_dir_all(&icons).unwrap();
        std::fs::write(base.path().join("secret.png"), b"secret").unwrap();
        let roots = vec![icons];

        for bad in [
            "../secret.png",
            "sub/../../secret.png",
            "%2e%2e/secret.png",
            "%252e%252e/secret.png",
            "..\\secret.png",
            "sub\\icon.png",
            "icon%00.png",
            "icon\0.png",
            "C:secret.png",
            "/etc/passwd.png",
            "",
        ] {
            let err = resolve_icon_path(bad, &roots).unwrap_err();
            assert!(
                matches!(err, IconError::Forbidden(_) | IconError::BadRequest(_)),
                "expected rejection for {bad:?}, got {err:?}"
            );
        }

        // HTTP-level host traversal check.
        let resp = handle_icon_request(&make_req("poe-icon://../secret.png"), &roots);
        assert_eq!(resp.status(), StatusCode::FORBIDDEN);
    }

    #[test]
    fn rejects_disallowed_extensions() {
        let base = tempfile::tempdir().unwrap();
        std::fs::write(base.path().join("notes.txt"), b"hello").unwrap();
        std::fs::write(base.path().join("config.json"), b"{}").unwrap();
        std::fs::write(base.path().join("page.html"), b"<html/>").unwrap();
        std::fs::write(base.path().join("payload.exe"), b"mz").unwrap();
        std::fs::write(base.path().join("noext"), b"raw").unwrap();
        let roots = vec![base.path().to_path_buf()];

        for bad in [
            "notes.txt",
            "config.json",
            "page.html",
            "payload.exe",
            "noext",
        ] {
            let resp =
                handle_icon_request(&make_req(&format!("poe-icon://localhost/{bad}")), &roots);
            assert_eq!(
                resp.status(),
                StatusCode::FORBIDDEN,
                "expected 403 for {bad}"
            );
        }
    }

    #[cfg(unix)]
    #[test]
    fn rejects_symlink_escaping_allowed_root() {
        let base = tempfile::tempdir().unwrap();
        let icons = base.path().join("icons");
        std::fs::create_dir_all(&icons).unwrap();
        let outside = base.path().join("outside.png");
        std::fs::write(&outside, b"outside").unwrap();
        std::os::unix::fs::symlink(&outside, icons.join("escape.png")).unwrap();

        let err = resolve_icon_path("escape.png", &[icons]).unwrap_err();
        assert_eq!(err, IconError::Forbidden("icon escapes allowed directory"));
    }
}
