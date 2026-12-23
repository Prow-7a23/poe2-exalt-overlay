//! Screen rectangle clamping and PoE 2 stash grid coordinate math.

use poe2_core::text::round_py;
use serde::{Deserialize, Serialize};

/// Integer pixel rectangle supporting negative multi-monitor coordinates.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
}

impl Rect {
    /// Construct a new rectangle.
    pub const fn new(x: i32, y: i32, width: i32, height: i32) -> Self {
        Self {
            x,
            y,
            width,
            height,
        }
    }

    /// Exclusive right edge coordinate (`x + width`, saturating).
    pub const fn right(self) -> i32 {
        self.x.saturating_add(self.width)
    }

    /// Exclusive bottom edge coordinate (`y + height`, saturating).
    pub const fn bottom(self) -> i32 {
        self.y.saturating_add(self.height)
    }

    /// Returns `true` when width or height is non-positive.
    pub const fn is_empty(self) -> bool {
        self.width <= 0 || self.height <= 0
    }

    /// Returns `true` when pixel `(px, py)` lies inside `[x, right) × [y, bottom)`.
    pub const fn contains(self, px: i32, py: i32) -> bool {
        px >= self.x && px < self.right() && py >= self.y && py < self.bottom()
    }
}

/// Clamp `rect` so that it fits completely within `work_area`.
///
/// Works with negative multi-monitor coordinates and shrinks oversized rectangles down
/// to `work_area.width` / `work_area.height`. If `work_area` is empty, returns `rect` unchanged.
pub fn clamp_rect_to_work_area(rect: Rect, work_area: Rect) -> Rect {
    if work_area.is_empty() {
        return rect;
    }
    let width = rect.width.clamp(0, work_area.width);
    let height = rect.height.clamp(0, work_area.height);
    let max_x = work_area
        .x
        .saturating_add(work_area.width.saturating_sub(width));
    let max_y = work_area
        .y
        .saturating_add(work_area.height.saturating_sub(height));
    let x = rect.x.clamp(work_area.x, max_x);
    let y = rect.y.clamp(work_area.y, max_y);
    Rect::new(x, y, width, height)
}

/// Normalized stash grid calibration configuration.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct StashGridConfig {
    /// Normalized stash rectangle `[x, y, width, height]` as fractions of screen dimensions.
    pub rect: [f64; 4],
    /// Stash tab grid size (`12` for normal tabs, `24` for quad tabs).
    pub grid_size: u32,
}

impl StashGridConfig {
    /// Normal 12×12 stash tab configuration.
    pub const fn normal(rect: [f64; 4]) -> Self {
        Self {
            rect,
            grid_size: 12,
        }
    }

    /// Quad 24×24 stash tab configuration.
    pub const fn quad(rect: [f64; 4]) -> Self {
        Self {
            rect,
            grid_size: 24,
        }
    }

    /// Returns `true` when `grid_size > 0` and `rect` contains finite positive dimensions.
    pub fn is_valid(&self) -> bool {
        let [x, y, w, h] = self.rect;
        self.grid_size > 0
            && x.is_finite()
            && y.is_finite()
            && w.is_finite()
            && h.is_finite()
            && w > 0.0
            && h > 0.0
    }
}

impl Default for StashGridConfig {
    /// Default normalized coordinates matching `stash_highlight_overlay.py` on 1920×1080.
    fn default() -> Self {
        Self {
            rect: [0.0084, 0.145, 0.3375, 0.60],
            grid_size: 12,
        }
    }
}

fn grid_pixel_bounds(
    config: &StashGridConfig,
    screen_w: u32,
    screen_h: u32,
) -> Option<(f64, f64, f64, f64)> {
    if !config.is_valid() || screen_w == 0 || screen_h == 0 {
        return None;
    }
    let [nx, ny, nw, nh] = config.rect;
    let sw = f64::from(screen_w);
    let sh = f64::from(screen_h);
    Some((nx * sw, ny * sh, nw * sw, nh * sh))
}

/// Map a stash cell `(col, row)` to a pixel [`Rect`] using banker's rounding (`round_py`).
///
/// Returns `None` if the config or screen dimensions are invalid, `(col, row)` is out of
/// bounds, or the resulting cell collapses to zero width/height.
pub fn cell_to_pixel_rect(
    config: &StashGridConfig,
    screen_w: u32,
    screen_h: u32,
    col: u32,
    row: u32,
) -> Option<Rect> {
    if col >= config.grid_size || row >= config.grid_size {
        return None;
    }
    let (gx, gy, gw, gh) = grid_pixel_bounds(config, screen_w, screen_h)?;
    let g = f64::from(config.grid_size);
    let cw = gw / g;
    let ch = gh / g;
    let x0 = round_py(gx + f64::from(col) * cw, 0) as i32;
    let y0 = round_py(gy + f64::from(row) * ch, 0) as i32;
    let x1 = round_py(gx + f64::from(col + 1) * cw, 0) as i32;
    let y1 = round_py(gy + f64::from(row + 1) * ch, 0) as i32;
    let width = x1.saturating_sub(x0);
    let height = y1.saturating_sub(y0);
    if width <= 0 || height <= 0 {
        return None;
    }
    Some(Rect::new(x0, y0, width, height))
}

/// Map a screen pixel `(px, py)` back to a stash cell `(col, row)`.
///
/// Returns `None` if the pixel lies outside the calibrated stash rectangle or if the
/// config/screen dimensions are invalid.
pub fn pixel_to_cell(
    config: &StashGridConfig,
    screen_w: u32,
    screen_h: u32,
    px: i32,
    py: i32,
) -> Option<(u32, u32)> {
    let (gx, gy, gw, gh) = grid_pixel_bounds(config, screen_w, screen_h)?;
    let pxf = f64::from(px);
    let pyf = f64::from(py);
    if pxf < gx || pyf < gy || pxf >= gx + gw || pyf >= gy + gh {
        return None;
    }
    let g = f64::from(config.grid_size);
    let col = ((pxf - gx) / gw * g).floor();
    let row = ((pyf - gy) / gh * g).floor();
    if col < 0.0 || row < 0.0 {
        return None;
    }
    let col_u = col as u32;
    let row_u = row as u32;
    if col_u >= config.grid_size || row_u >= config.grid_size {
        return None;
    }
    Some((col_u, row_u))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clamp_rect_handles_negative_multimonitor_coords() {
        let left_monitor = Rect::new(-1920, 0, 1920, 1080);

        // Off the top-left of left monitor
        assert_eq!(
            clamp_rect_to_work_area(Rect::new(-2100, -40, 400, 300), left_monitor),
            Rect::new(-1920, 0, 400, 300)
        );
        // Past bottom-right edge of left monitor
        assert_eq!(
            clamp_rect_to_work_area(Rect::new(-100, 950, 400, 300), left_monitor),
            Rect::new(-400, 780, 400, 300)
        );
        // Negative vertical monitor above primary
        let top_monitor = Rect::new(0, -1440, 2560, 1440);
        assert_eq!(
            clamp_rect_to_work_area(Rect::new(2500, -1600, 300, 200), top_monitor),
            Rect::new(2260, -1440, 300, 200)
        );
    }

    #[test]
    fn clamp_rect_handles_oversized_and_inside_windows() {
        let work = Rect::new(0, 0, 1280, 720);
        assert_eq!(
            clamp_rect_to_work_area(Rect::new(-50, -50, 1920, 1080), work),
            Rect::new(0, 0, 1280, 720)
        );
        let inside = Rect::new(100, 120, 400, 300);
        assert_eq!(clamp_rect_to_work_area(inside, work), inside);
        assert_eq!(
            clamp_rect_to_work_area(inside, Rect::new(0, 0, 0, 0)),
            inside
        );
    }

    #[test]
    fn stash_grid_round_trip_12x12_and_24x24() {
        for grid_size in [12u32, 24u32] {
            let cfg = StashGridConfig {
                rect: [0.0084, 0.145, 0.3375, 0.60],
                grid_size,
            };
            for row in 0..grid_size {
                for col in 0..grid_size {
                    let r =
                        cell_to_pixel_rect(&cfg, 1920, 1080, col, row).expect("valid cell rect");
                    assert!(!r.is_empty());
                    let cx = r.x + r.width / 2;
                    let cy = r.y + r.height / 2;
                    assert_eq!(
                        pixel_to_cell(&cfg, 1920, 1080, cx, cy),
                        Some((col, row)),
                        "round-trip failed for grid={grid_size} ({col}, {row}) center=({cx}, {cy})"
                    );
                }
            }
            assert_eq!(cell_to_pixel_rect(&cfg, 1920, 1080, grid_size, 0), None);
            assert_eq!(cell_to_pixel_rect(&cfg, 1920, 1080, 0, grid_size), None);
            assert_eq!(pixel_to_cell(&cfg, 1920, 1080, 0, 0), None);
            assert_eq!(pixel_to_cell(&cfg, 1920, 1080, 1919, 1079), None);
        }
    }

    #[test]
    fn stash_grid_rejects_invalid_configs() {
        let zero_grid = StashGridConfig {
            rect: [0.1, 0.1, 0.5, 0.5],
            grid_size: 0,
        };
        assert_eq!(cell_to_pixel_rect(&zero_grid, 1920, 1080, 0, 0), None);
        assert_eq!(pixel_to_cell(&zero_grid, 1920, 1080, 500, 500), None);

        let nan_rect = StashGridConfig {
            rect: [f64::NAN, 0.1, 0.5, 0.5],
            grid_size: 12,
        };
        assert_eq!(cell_to_pixel_rect(&nan_rect, 1920, 1080, 0, 0), None);
        assert_eq!(pixel_to_cell(&nan_rect, 1920, 1080, 500, 500), None);

        let normal = StashGridConfig::default();
        assert_eq!(cell_to_pixel_rect(&normal, 0, 1080, 0, 0), None);
        assert_eq!(pixel_to_cell(&normal, 1920, 0, 100, 200), None);
    }

    #[test]
    fn stash_grid_exact_pixel_boundaries() {
        let cfg = StashGridConfig::normal([0.0, 0.0, 1.0, 1.0]);
        let r0 = cell_to_pixel_rect(&cfg, 1200, 1200, 0, 0).unwrap();
        assert_eq!(r0, Rect::new(0, 0, 100, 100));
        assert_eq!(pixel_to_cell(&cfg, 1200, 1200, 0, 0), Some((0, 0)));
        assert_eq!(pixel_to_cell(&cfg, 1200, 1200, 99, 99), Some((0, 0)));
        assert_eq!(pixel_to_cell(&cfg, 1200, 1200, 100, 0), Some((1, 0)));
        assert_eq!(pixel_to_cell(&cfg, 1200, 1200, 1199, 1199), Some((11, 11)));
        assert_eq!(pixel_to_cell(&cfg, 1200, 1200, 1200, 1199), None);
        assert_eq!(pixel_to_cell(&cfg, 1200, 1200, -1, 0), None);
    }
}
