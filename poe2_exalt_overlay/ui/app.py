"""Uygulama denetleyicisi, sistem tepsisi ve arka plan iş parçacığı yönetimi."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid
import weakref
import webbrowser
from collections import deque
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThread, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from .. import __fork_version__, __version__
from ..alerts import classify_value_tier, play_value_chime, stop_live_drop_alert
from ..ascendancy import (
    AscendancyFinder,
    AscendancySearchOptions,
    AscendancySearchResult,
    build_ascendancy_trade_query,
)
from ..build_profile import (
    BUILD_PRESETS,
    BuildProfile,
    aggregate_equipped_profile,
    load_build_profile,
    save_build_profile,
)
from ..client_log import (
    ClientLogTailer,
    DetectedClientCharacter,
    get_current_zone_status,
    get_latest_client_character,
)
from ..client_normalizer import load_client_lang_map
from ..config import (
    AppConfig,
    DOCK_TAB_KEYS,
    VALID_CHAR_SYNC_INTERVALS,
    get_config_dir,
    get_trade_host,
    set_display_currency,
    set_display_exalted_per_chaos,
    set_trade_host,
)
from ..craft_advisor import CraftAdvisor, load_craft_pools
from ..data_updater import DataUpdateInfo, HotDataUpdater
from ..dump_triage import triage_items, triage_map_by_id
from ..economy_client import EconomyClient
from ..atlas_tree_map import reset_atlas_tree_map_cache
from ..conquerors_client import ConquerorsClient
from ..endgame_guide import clear_endgame_cache
from ..i18n import get_language, set_language, slot_label, t
from ..icon_resolver import get_icon_resolver
from ..item_details import ItemDetailsClient
from ..item_parser import parse_item_text, reset_base_item_class_cache
from ..live_watcher import LiveSearchWatcher, WatchRule, clamp_poll_interval
from ..live_watches_store import LiveWatchStore
from ..models import (
    CraftPlanResult,
    CurrencyRates,
    EconomyQuote,
    ParsedItem,
    PriceCheckContext,
    ShopItemAudit,
    ShopScanResult,
    TradeActionResult,
    TradeFilterRow,
    TradeListing,
    TradeSearchResult,
    UpgradeSearchOptions,
    UpgradeSearchResult,
)
from ..news_client import (
    NewsClient,
    NewsFeedSnapshot,
    ServerNotice,
    detect_api_maintenance_notice,
)
from ..poe_oauth import (
    ParsedPoB2Import,
    PoECharacterSummary,
    PoEOAuthClient,
    PoEOAuthError,
    SyncedCharacter,
    _norm_char_key,
    classes_match_for_pob_character,
    default_poe2_build_dirs,
    is_oauth_client_pending_approval,
    looks_like_pob2_clipboard,
    normalize_poe_ninja_account_key,
)
from ..pricer import PriceChecker
from ..samples import SAMPLE_DESECRATED_SWORD, SAMPLE_LEVELING_SWORD
from ..session_tracker import SessionTracker, save_snapshot
from ..shop_tracker import ShopTracker, compute_profit_ledger
from ..smart_search_presets import apply_extra_filters_to_payload, extract_unique_stat_options
from ..stat_matcher import (
    StatMatcher,
    build_trade_site_url,
    decode_trade_query_slug,
    to_live_trade_url,
)
from ..trade_client import PoeSessionCheckResult, Trade2Client, build_account_shop_query, localize_trade_api_error
from ..tr_item_normalizer import is_poe2_item_text
from ..upgrade_finder import (
    SLOT_ORDER,
    EquippedGearStore,
    UpgradeFinder,
    _norm_gear_char_key,
    infer_gear_slot,
)
from ..updater import (
    AppUpdater,
    FORK_LATEST_RELEASE_API,
    FORK_RELEASES_PAGE_URL,
    UpdateCheckResult,
    UpdateInfo,
)
from ..win_hook import (
    IS_WINDOWS,
    VK_U,
    Win32HotkeyFilter,
    bring_window_to_front,
    find_poe2_hwnd,
    flash_window_taskbar,
    get_foreground_window_info,
    is_poe2_title,
    parse_hotkey,
    relaunch_as_admin,
    restore_window_focus,
    send_poe2_chat_command,
    send_poe2_key,
    send_quick_reply_preset,
    set_window_topmost,
    trigger_poe2_copy,
)
from .cheatsheet_overlay import CheatSheetOverlay
from .dashboard_window import DashboardWindow
from .ingame_dock import IngameDockWidget
from .live_search_window import LiveSearchWindow, sanitize_live_query_payload
from .live_vertical_dock import LiveVerticalDockWidget
from .pob_import_dialog import PoBImportDialog, prompt_pob_character_name
from .overlay_window import OverlayWindow
from .passive_tree_dialog import PassiveTreePickerDialog
from .stash_highlight_overlay import StashHighlightOverlay
from .theme import DARK_QSS, create_exalt_icon, ensure_fusion_style, format_exalted
from .update_dialogs import UpdateAvailableDialog, WhatsNewDialog

logger = logging.getLogger(__name__)


class _WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class _AsyncWorker(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            res = self.fn()
            self.signals.finished.emit(res)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class _ShopBatchSignals(QObject):
    item_updated = Signal(object)
    progress = Signal(str)
    finished = Signal(str)


class _ShopBatchWorker(QRunnable):
    """Dükkan eşyalarını Trade2 hız limitine saygı duyarak sırayla kıyaslar."""

    def __init__(
        self,
        tracker: ShopTracker,
        audits: list[ShopItemAudit],
        league: str,
        rates: CurrencyRates,
        account_name: str,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self.tracker = tracker
        self.audits = audits
        self.league = league
        self.rates = rates
        self.account_name = account_name
        self.cancel_event = cancel_event
        self.signals = _ShopBatchSignals()

    def run(self) -> None:
        done_cnt = 0
        total = min(len(self.audits), 12)
        for idx, audit in enumerate(self.audits[:12], start=1):
            if self.cancel_event.is_set():
                self.signals.finished.emit(t("app.shop.batch_stopped", done=done_cnt, total=total))
                return

            self.signals.progress.emit(
                t("app.shop.batch_progress", idx=idx, total=total, title=audit.item.display_title)
            )
            updated = self.tracker.audit_item_live(audit, self.league, self.rates, account_name=self.account_name)
            note_low = (updated.note or "").lower()

            if "403" in note_low:
                self.signals.item_updated.emit(updated)
                self.signals.finished.emit(updated.note)
                return

            if any(tok in note_low for tok in ("429", "hız limiti", "rate limit", "限流")) and not self.cancel_event.is_set():
                for sec_left in range(12, 0, -1):
                    if self.cancel_event.is_set():
                        self.signals.finished.emit(t("app.shop.batch_stopped", done=done_cnt, total=total))
                        return
                    self.signals.progress.emit(t("app.shop.batch_wait", sec=sec_left))
                    time.sleep(1.0)
                updated = self.tracker.audit_item_live(audit, self.league, self.rates, account_name=self.account_name)

            self.signals.item_updated.emit(updated)
            done_cnt += 1

            # İstekler arasında kısa bekleme
            for _ in range(4):
                if self.cancel_event.is_set():
                    break
                time.sleep(0.2)

        msg = t("app.shop.batch_done", done=done_cnt, total=total)
        if len(self.audits) > total:
            msg += t("app.shop.batch_done_more", rem=len(self.audits) - total)
        self.signals.finished.emit(msg)


class _DownloadSignals(QObject):
    progress = Signal(int, int)
    finished = Signal(str)
    failed = Signal(str)


class _DownloadWorker(QRunnable):
    def __init__(self, updater: AppUpdater, info: UpdateInfo, cancel_event: threading.Event) -> None:
        super().__init__()
        self.updater = updater
        self.info = info
        self.cancel_event = cancel_event
        self.signals = _DownloadSignals()

    def run(self) -> None:
        try:
            path = self.updater.download_update(
                self.info,
                progress_cb=lambda done, total: self.signals.progress.emit(done, total),
                cancel_event=self.cancel_event,
            )
            self.signals.finished.emit(str(path))
        except Exception as exc:
            self.signals.failed.emit(str(exc))


def launch_external_url(url: str) -> bool:
    """Open an external HTTP(S) URL safely from the Qt main GUI thread (Windows STA + fallback)."""
    target = (url or "").strip()
    if not target:
        return False
    qurl = QUrl.fromEncoded(target.encode("utf-8"))
    if qurl.isValid() and qurl.scheme().lower() in ("http", "https"):
        try:
            if QDesktopServices.openUrl(qurl):
                return True
        except Exception as exc:
            logger.debug("QDesktopServices.openUrl failed for %s: %s", target, exc)
    if IS_WINDOWS and hasattr(os, "startfile"):
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return True
        except Exception as exc:
            logger.debug("os.startfile failed for %s: %s", target, exc)
    try:
        return bool(webbrowser.open(target, new=2))
    except Exception as exc:
        logger.warning("webbrowser.open failed for %s: %s", target, exc)
        return False


_AUTO_HIDEOUT_POST_SUCCESS_COOLDOWN_S = 6.0
_AUTO_HIDEOUT_MAX_ATTEMPTED_IDS = 2000


class PoE2OverlayController(QObject):
    """Overlay, Dashboard, Tray ve Win32 kısayollarını koordine eder."""

    _AUTO_HIDEOUT_POST_SUCCESS_COOLDOWN_S = _AUTO_HIDEOUT_POST_SUCCESS_COOLDOWN_S
    _open_url_requested_sig = Signal(str, bool)
    _oauth_auth_url_ready_sig = Signal(int, str)
    _oauth_login_done_sig = Signal(int, object)
    _oauth_login_err_sig = Signal(int, str)
    _poesessid_expired_from_worker_sig = Signal(object)

    HK_PRICE_CHECK = 1
    HK_OPEN_TRADE = 2
    HK_QUICK_SEARCH = 3
    HK_TOGGLE_DASHBOARD = 4
    HK_HIDEOUT = 5

    def __init__(self, qt_app: QApplication, config: AppConfig | None = None) -> None:
        super().__init__()
        self.app = qt_app
        ensure_fusion_style(self.app)
        self.app.setQuitOnLastWindowClosed(False)
        if self.app.styleSheet() != DARK_QSS:
            self.app.setStyleSheet(DARK_QSS)
        self.app.setWindowIcon(create_exalt_icon())

        self.config = config or AppConfig.load()
        set_language(self.config.language)
        set_trade_host(self.config.trade_host)
        set_display_currency(self.config.display_currency)
        self.economy = EconomyClient()
        self.matcher = StatMatcher()
        self.trade = Trade2Client(poesessid=self.config.poesessid)
        self.trade.on_auth_expired = lambda res: self._poesessid_expired_from_worker_sig.emit(res)
        self._poesessid_check_seq: int = 0
        self._poesessid_init_timer: QTimer | None = None
        self._poesessid_health_timer = QTimer(self)
        self._poesessid_health_timer.setInterval(30 * 60 * 1000)
        self._poesessid_health_timer.timeout.connect(self._on_poesessid_periodic_check)
        self.pricer = PriceChecker(self.config, self.economy, self.matcher, self.trade)
        self.shop_tracker = ShopTracker(
            self.config,
            self.economy,
            self.matcher,
            self.trade,
            max_sold_history=self.config.shop_max_sold_history,
        )
        self.gear_store = EquippedGearStore()
        self.upgrade_finder = UpgradeFinder(self.config, self.economy, self.matcher, self.trade)
        self.ascendancy_finder = AscendancyFinder(self.config, self.trade, self.economy, self.matcher)
        self.craft_advisor = CraftAdvisor(self.economy)
        self.updater = AppUpdater()
        self.updater.cleanup_old_downloads()
        self.fork_updater = AppUpdater(
            api_url=FORK_LATEST_RELEASE_API,
            releases_page_url=FORK_RELEASES_PAGE_URL,
        )
        self._whats_new_dlg: WhatsNewDialog | None = None
        self._update_dlg: UpdateAvailableDialog | None = None
        self._update_cancel = threading.Event()
        self._update_check_in_flight = False
        self._fork_update_check_in_flight = False
        self.data_updater = HotDataUpdater()
        self._data_update_in_flight = False
        self.conquerors = ConquerorsClient()
        self._conquerors_in_flight = False

        # Faz 2: Session Tracker, Client.txt Tailer, Build Profile & Ledger state
        self._session_state_path = get_config_dir() / "session_state.json"
        self._client_log_tailer = ClientLogTailer(
            self.config.client_log_path or None,
            start_at_end=True,
        )
        self._session_tracker = SessionTracker()
        self._session_last_sale_text: str = ""
        self._seen_sold_ids: set[str] = set()
        self._shop_sold_baseline_done: bool = False
        self._last_sold_events: list[Any] = []
        self._build_profile: BuildProfile = load_build_profile()

        self.overlay = OverlayWindow()
        self.live_search_win = LiveSearchWindow()
        self.live_search_win.set_catalog_provider(self.matcher)
        self.live_search_win.set_rate_limit_provider(self.trade.limiter.remaining_wait)
        self.live_search_win.new_ids_received.connect(self._fetch_live_search_ids)
        self.live_search_win.poll_watch_requested.connect(self._poll_live_search_watch)
        self.live_search_win.verify_listings_requested.connect(self._verify_live_search_listings)
        self.live_search_win.search_requested.connect(self._start_filtered_live_search)
        self.live_search_win.hideout_requested.connect(
            lambda lst: self._travel_to_hideout(lst, source="live_search")
        )
        self.live_search_win.open_url_requested.connect(self._open_url)
        self.live_search_win.open_settings_requested.connect(self._open_settings_from_live_search)
        self._live_watches_store = LiveWatchStore(get_config_dir() / "live_watches.json")
        self.live_search_win.set_poesessid(self.config.poesessid)
        self.live_search_win.set_external_watch_starter(True)
        self.live_search_win.watches_changed.connect(self._persist_live_watches)
        self.live_search_win.watch_start_requested.connect(self._on_live_watch_start_requested)
        self.live_search_win.restore_saved_watches(
            self._live_watches_store.load(),
            poesessid=self.config.poesessid,
        )
        self.overlay.apply_ui_layout((self.config.ui_layout or {}).get("overlay"))
        self.overlay.url_builder = self.pricer.build_trade_url
        self.overlay.setWindowOpacity(self.config.overlay_opacity)
        self.overlay.set_equipped_provider(self._lookup_equipped_for_item)
        self.overlay.set_build_profile(self._build_profile)
        self.overlay.set_alert_settings(
            self.config.alerts_enabled,
            self.config.alerts_mid_exalted,
            self.config.alerts_high_divines,
        )
        self.dashboard = DashboardWindow(self.config)
        self.item_details = ItemDetailsClient()
        self.dashboard.set_item_details_client(self.item_details)
        self.dashboard.set_item_name_catalog(self.matcher.all_item_names())
        self.dashboard.set_stat_catalog_provider(self.matcher)
        self.dashboard.set_data_pack_version(self.data_updater.local_data_version())
        self.dashboard.build_tab.set_profile(self._build_profile, emit_signal=False)
        self.dashboard.set_craft_build_profile(self._build_profile)
        self.dashboard.set_endgame_build_profile(self._build_profile)
        self.dashboard.filter_tab.set_preset_key(self.config.active_build_preset)
        self.cheatsheet = CheatSheetOverlay()
        self._last_market_quotes: list[EconomyQuote] = []
        self._market_filter_seq: int = 0
        self._market_live_req_seq: int = 0
        self._last_shop_audits: list[ShopItemAudit] = []
        self._watcher = LiveSearchWatcher(get_config_dir() / "live_watcher.json")
        self._watcher.load()
        self._watcher_in_flight = False
        self.dashboard.watcher_tab.set_rules(self._watcher.rules)
        self.dashboard.watcher_tab.set_hits(self._watcher.hits)
        self.dashboard.watcher_tab.set_running(bool(self.config.watcher_enabled))
        self.dashboard.watcher_tab.set_interval(clamp_poll_interval(self.config.watcher_interval_s))
        self.dock = IngameDockWidget(hotkey_label=self.config.hotkey_toggle_dashboard)
        self.dock.set_dock_opacity(self.config.dock_opacity)
        self.dock.set_visible_tabs(self.config.dock_visible_tabs)
        self.dock.set_quick_replies(self.config.chat_macros_enabled, self.config.quick_replies)
        self.dock.set_hud_enabled(self.config.session_hud_enabled)
        self.dock.set_hud_chip_options(
            show_char=self.config.hud_show_character,
            show_chaos=self.config.hud_show_chaos,
            show_zone=self.config.hud_show_zone,
            show_deaths=self.config.hud_show_deaths,
            show_build=self.config.hud_show_build,
        )
        self.dock.restore_position((self.config.ui_layout or {}).get("dock_pos"))
        if hasattr(self.dock, "set_live_vertical_dock_enabled"):
            self.dock.set_live_vertical_dock_enabled(bool(self.config.show_live_vertical_dock))

        self.live_vertical_dock = LiveVerticalDockWidget()
        self.live_vertical_dock.set_dock_opacity(self.config.dock_opacity)
        self.live_vertical_dock.set_sound_enabled(
            bool(getattr(self.live_search_win, "_sound_enabled", True))
        )
        self.live_vertical_dock.restore_position(
            (self.config.ui_layout or {}).get("live_vertical_dock_pos")
        )

        self.poe_oauth = PoEOAuthClient(
            client_id=self.config.oauth_client_id,
            redirect_uri=self.config.oauth_redirect_uri,
        )
        if self.poe_oauth.client_id and not self.config.oauth_client_id:
            self.config.oauth_client_id = self.poe_oauth.client_id
            self.dashboard.oauth_client_id_edit.setText(self.config.oauth_client_id)
        self._char_sync_in_flight: bool = False
        self._oauth_login_seq: int = 0
        self._pending_oauth_url: str = ""
        self._oauth_lowered_topmost: bool = False
        self._char_sync_init_timer: QTimer | None = None
        self._char_sync_timer = QTimer(self)
        self._char_sync_timer.timeout.connect(self._on_auto_char_sync_tick)
        self._pob_dialog: PoBImportDialog | None = None
        if self.poe_oauth.is_authenticated:
            self._cached_char_list: list[PoECharacterSummary] = self.poe_oauth.store.load_character_list()
            self._synced_character: SyncedCharacter | None = self.poe_oauth.store.load_synced_character()
        else:
            self._cached_char_list = self.poe_oauth.list_characters_auto(
                fallback_league=self.config.league or "Standard",
            )
            raw_synced = self.poe_oauth.store.load_synced_character()
            if raw_synced is not None and self.poe_oauth.store.get_pob_character(raw_synced.name) is not None:
                self._synced_character = raw_synced
            elif self._cached_char_list:
                first_pob = self.poe_oauth.store.get_pob_character(self._cached_char_list[0].id)
                self._synced_character = first_pob[0] if first_pob is not None else None
            else:
                self._synced_character = None
                self.poe_oauth.store.clear_synced_character()
            if (self.config.selected_char_name or "").startswith(("ninja:", "local:", "client:")):
                self.config.selected_char_name = (
                    self._cached_char_list[0].id if self._cached_char_list else ""
                )
        self._live_client_char: DetectedClientCharacter | None = None
        self._last_auto_current_char_key: str = ""
        self._manual_char_selection: bool = False

        self.stash_highlight = StashHighlightOverlay()
        self.stash_highlight.set_grid_config(
            self.config.stash_highlight_rect,
            self.config.stash_highlight_grid,
        )
        self.stash_highlight.set_enabled(self.config.stash_highlight_enabled)
        self.stash_highlight.set_heatmap_enabled(self.config.stash_heatmap_enabled)
        self._hotkey_sink = QWidget()
        self._failed_hotkeys: list[str] = []

        self._game_hwnd_to_restore: int = 0
        self._active_workers: set[QRunnable] = set()
        self._shutting_down = False
        self._whats_new_timer: QTimer | None = None
        self._update_check_timer: QTimer | None = None
        self._fork_update_check_timer: QTimer | None = None
        self._ctx_history_ids: dict[int, str] = {}
        init_layout = self.config.ui_layout if isinstance(self.config.ui_layout, dict) else {}
        init_dock = init_layout.get("dock_pos")
        self._last_dock_pos: list[int] | None = (
            [int(init_dock[0]), int(init_dock[1])]
            if isinstance(init_dock, (list, tuple)) and len(init_dock) == 2
            else None
        )
        init_live_v_dock = init_layout.get("live_vertical_dock_pos")
        self._last_live_vertical_dock_pos: list[int] | None = (
            [int(init_live_v_dock[0]), int(init_live_v_dock[1])]
            if isinstance(init_live_v_dock, (list, tuple)) and len(init_live_v_dock) == 2
            else None
        )
        init_overlay = init_layout.get("overlay")
        self._last_overlay_layout: dict[str, Any] | None = (
            dict(init_overlay) if isinstance(init_overlay, dict) and init_overlay else None
        )
        self._batch_cancel = threading.Event()
        self._shop_league: str = ""
        self._shop_rates: CurrencyRates | None = None
        self._current_craft_item: ParsedItem | None = None
        self._live_fetch_queue: deque[tuple[str, str, list[str], int]] = deque()
        self._live_fetch_in_flight: bool = False
        self._live_fetch_timer = QTimer(self)
        self._live_fetch_timer.setSingleShot(True)
        self._live_fetch_timer.timeout.connect(self._drain_live_fetch_queue)
        self._auto_ho_lock = threading.Lock()
        self._auto_ho_attempted_ids: set[str] = set()
        self._auto_ho_attempted_order: deque[str] = deque()
        self._auto_ho_cooldown_until: float = 0.0

        self._dock_watch_timer = QTimer(self)
        self._dock_watch_timer.setInterval(600)
        self._dock_watch_timer.timeout.connect(self._sync_dock_visibility)
        self._dock_watch_timer.timeout.connect(self._sync_live_vertical_dock_visibility)
        self._dock_watch_timer.start()

        self._session_timer = QTimer(self)
        self._session_timer.setInterval(1500)
        self._session_timer.timeout.connect(self._poll_session_tick)
        self._session_timer.start()

        self._watcher_timer = QTimer(self)
        self._watcher_timer.setInterval(15000)
        self._watcher_timer.timeout.connect(self._poll_watcher_tick)
        if self.config.watcher_enabled:
            self._watcher_timer.start()

        self.news_client = NewsClient()
        self._news_in_flight = False
        self._news_init_timer: QTimer | None = None
        self._news_timer = QTimer(self)
        self._news_timer.setInterval(300_000)
        self._news_timer.timeout.connect(lambda: self.refresh_news(force=False))
        self._active_live_notice: ServerNotice | None = None
        self._last_news_snapshot: NewsFeedSnapshot | None = None
        self._dismissed_notice_ids: set[str] = set()
        self._dash_taskbar_flashing: bool = False
        self._last_live_tray_toast_ts: float = 0.0
        self.dashboard.news_ticker.set_ticker_enabled(bool(self.config.show_news_ticker))
        self.dashboard.news_ticker.set_alerts_enabled(bool(self.config.maintenance_alerts_enabled))
        self._apply_reduced_motion_all()
        self._apply_accessible_names_all()

        self._wire_signals()
        self._setup_tray()
        init_name = ""
        init_lvl = 0
        if self._synced_character is not None and (self._synced_character.name or "").strip():
            init_name = self._synced_character.name.strip()
            init_lvl = int(self._synced_character.level or 0)
        elif (self.config.selected_char_name or "").strip():
            init_name = self.config.selected_char_name.strip()
            init_lvl = self._resolve_cached_char_level(init_name) or int(self.config.character_level or 0)
        if init_name:
            defer_legacy = (
                self.gear_store.is_legacy_unmigrated()
                and not self._cached_char_list
                and init_lvl > 0
                and init_lvl < self.gear_store.legacy_max_req_level()
            )
            if not defer_legacy:
                self._switch_active_gear_character(init_name, char_level=init_lvl, load_ui=False)
        self._load_equipped_gear_into_ui()
        self._restore_cached_oauth_into_ui()

        self._sync_live_vertical_dock_watches()
        init_auto_cnt = (
            self.live_search_win.auto_hideout_watch_count()
            if hasattr(self.live_search_win, "auto_hideout_watch_count")
            else 0
        )
        if hasattr(self.live_vertical_dock, "set_auto_hideout_state"):
            self.live_vertical_dock.set_auto_hideout_state(init_auto_cnt > 0, init_auto_cnt)
        init_sess = (self.config.poesessid or "").strip()
        self.live_vertical_dock.set_poesessid_state("unknown" if init_sess else "missing")
        if not init_sess:
            self.dashboard.set_poesessid_check_state("missing")
        self._sync_live_vertical_dock_visibility()

        self.hotkey_filter = Win32HotkeyFilter(self._on_win32_hotkey)
        self.app.installNativeEventFilter(self.hotkey_filter)
        self._register_hotkeys()
        self.app.aboutToQuit.connect(self._cleanup)

    def _wire_signals(self) -> None:
        self._open_url_requested_sig.connect(self._open_url_on_main_thread)
        self._oauth_auth_url_ready_sig.connect(self._on_oauth_auth_url_ready)
        self._oauth_login_done_sig.connect(self._on_oauth_login_done)
        self._oauth_login_err_sig.connect(self._on_oauth_login_err)
        self._poesessid_expired_from_worker_sig.connect(
            lambda res: self._on_poesessid_check_result(res, user_initiated=False)
        )

        self.overlay.trade_search_requested.connect(self._run_trade_search)
        self.overlay.open_trade_url_requested.connect(self._open_url)
        self.overlay.live_search_requested.connect(self._open_overlay_live_search)
        self.overlay.hideout_travel_requested.connect(lambda lst: self._travel_to_hideout(lst, source="overlay"))
        self.overlay.quick_search_query_changed.connect(self._update_quick_search)
        self.overlay.quick_item_selected.connect(self._open_quote_in_overlay)
        self.overlay.find_upgrade_requested.connect(self._send_overlay_item_to_upgrade)
        self.overlay.craft_advice_requested.connect(self._send_item_to_craft)
        self.overlay.closed_requested.connect(self._restore_game_focus)
        self.overlay.layout_changed.connect(self._save_overlay_layout)
        self.overlay.cheatsheet_requested.connect(self._open_cheatsheet)

        self.dashboard.refresh_requested.connect(lambda all_cats: self.refresh_economy(force=True, include_all=all_cats))
        self.dashboard.check_text_requested.connect(lambda txt: self.check_clipboard_text(txt, None))
        self.dashboard.open_quote_requested.connect(self._open_quote_in_overlay)
        self.dashboard.open_trade_url_requested.connect(self._open_url)
        self.dashboard.market_filter_changed.connect(self._update_dashboard_market)
        self.dashboard.market_live_search_requested.connect(self._run_market_live_search)
        self.dashboard.market_live_watch_requested.connect(self._run_market_live_watch)
        self.dashboard.market_hideout_requested.connect(
            lambda lst: self._travel_to_hideout(lst, source="market")
        )
        self.dashboard.market_item_detail_requested.connect(self._fetch_market_item_detail)
        self.dashboard.open_live_market_requested.connect(self._open_live_market_studio)
        self.dashboard.settings_saved.connect(self._apply_settings)
        self.dashboard.layout_changed.connect(self._save_ui_layout)
        self.dashboard.overlay_mode_toggled.connect(self._on_dashboard_overlay_mode_toggled)
        self.dashboard.hidden_to_game_requested.connect(self._on_dashboard_hidden_to_game)
        self.dashboard.language_changed.connect(self._on_language_changed)
        self.dashboard.check_updates_requested.connect(lambda: self.check_for_updates(manual=True))
        self.dashboard.check_fork_updates_requested.connect(lambda: self.check_for_fork_updates(manual=True))
        self.dashboard.relaunch_admin_requested.connect(self._relaunch_as_admin)
        self.dashboard.whats_new_requested.connect(self.show_whats_new_dialog)
        self.dashboard.check_data_update_requested.connect(self.check_and_install_data_pack)
        self.dashboard.reset_data_pack_requested.connect(self.reset_hot_data_pack)
        self.dashboard.cheatsheet_requested.connect(self._open_cheatsheet)
        self.dashboard.endgame_cheatsheet_requested.connect(self._open_cheatsheet)
        self.dashboard.endgame_conquerors_refresh_requested.connect(self._refresh_conquerors_castles)
        self.dashboard.news_refresh_requested.connect(lambda: self.refresh_news(force=True))
        self.dashboard.news_url_requested.connect(self._open_url)
        self.dashboard.maintenance_notice_dismissed.connect(self._on_maintenance_notice_dismissed)
        self.dashboard.verify_poesessid_requested.connect(
            lambda raw: self.verify_poesessid_async(raw, force=True, user_initiated=True)
        )
        if hasattr(self.dashboard, "live_vertical_dock_toggled"):
            self.dashboard.live_vertical_dock_toggled.connect(
                lambda on: self.set_live_vertical_dock_enabled(bool(on))
            )
        if hasattr(self.dashboard, "visibility_changed"):
            self.dashboard.visibility_changed.connect(
                lambda _vis: self._sync_live_vertical_dock_visibility()
            )

        self.dashboard.oauth_login_requested.connect(self._start_oauth_login)
        self.dashboard.oauth_cancel_requested.connect(self._cancel_oauth_login)
        self.dashboard.oauth_open_url_requested.connect(self._reopen_or_copy_oauth_url)
        self.dashboard.oauth_logout_requested.connect(self._logout_oauth)
        self.dashboard.char_list_refresh_requested.connect(
            lambda: self.refresh_poe2_character_list(auto_sync_selected=True, background=False)
        )
        self.dashboard.char_sync_requested.connect(self._on_manual_char_sync_requested)
        self.dashboard.char_passive_tree_requested.connect(self._open_character_passive_tree_viewer)
        self.dashboard.pob_paste_requested.connect(self._on_header_pob_paste_clicked)
        self.dashboard.pob_dialog_requested.connect(self._open_pob_import_dialog)
        self.dashboard.pob_delete_char_requested.connect(self._delete_pob_character)
        self.dashboard.dock_opacity_preview_changed.connect(self.dock.set_dock_opacity)
        self.dashboard.dock_opacity_preview_changed.connect(self.live_vertical_dock.set_dock_opacity)
        self.dashboard.dock_visible_tabs_preview_changed.connect(self.dock.set_visible_tabs)

        self.dock.tab_requested.connect(self._open_dashboard_tab_overlay)
        self.dock.watcher_requested.connect(self._open_watcher_overlay)
        self.dock.cheatsheet_requested.connect(self._open_cheatsheet)
        self.dock.toggle_dashboard_requested.connect(self.toggle_dashboard_overlay)
        self.dock.quick_reply_requested.connect(self._on_quick_reply_requested)
        self.dock.position_changed.connect(self._save_dock_position)
        self.dock.live_search_clicked.connect(self._open_live_search_from_dock)
        self.dock.live_quick_hideout_requested.connect(self._quick_hideout_from_dock)
        if hasattr(self.dock, "toggle_live_vertical_dock_requested"):
            self.dock.toggle_live_vertical_dock_requested.connect(self.toggle_live_vertical_dock)
        self.dock.maintenance_clicked.connect(self._on_dock_maintenance_clicked)

        self.live_vertical_dock.position_changed.connect(self._save_live_vertical_dock_position)
        self.live_vertical_dock.open_live_window_requested.connect(self._open_live_window_from_vertical_dock)
        self.live_vertical_dock.open_watch_requested.connect(self._open_watch_from_vertical_dock)
        self.live_vertical_dock.hideout_requested.connect(self._on_vertical_dock_hideout_requested)
        self.live_vertical_dock.open_url_requested.connect(self._open_url)
        self.live_vertical_dock.sound_toggled.connect(self._on_vertical_dock_sound_toggled)
        if hasattr(self.live_vertical_dock, "auto_hideout_toggled") and hasattr(
            self.live_search_win, "toggle_all_auto_hideout"
        ):
            self.live_vertical_dock.auto_hideout_toggled.connect(
                self.live_search_win.toggle_all_auto_hideout
            )
        self.live_vertical_dock.toggle_all_watches_requested.connect(
            self.live_search_win.toggle_all_watches_from_dock
        )
        self.live_vertical_dock.acknowledge_alerts_requested.connect(self._acknowledge_all_live_alerts)
        self.live_vertical_dock.renew_poesessid_requested.connect(self._open_settings_from_live_search)
        if hasattr(self.live_vertical_dock, "close_dock_requested"):
            self.live_vertical_dock.close_dock_requested.connect(
                lambda: self.set_live_vertical_dock_enabled(False)
            )

        if hasattr(self, "live_search_win"):
            if hasattr(self.live_search_win, "watch_summary_changed"):
                self.live_search_win.watch_summary_changed.connect(self._on_live_watch_summary_changed)
            if hasattr(self.live_search_win, "watches_changed"):
                self.live_search_win.watches_changed.connect(self._sync_live_vertical_dock_watches)
            if hasattr(self.live_search_win, "auto_hideout_state_changed") and hasattr(
                self.live_vertical_dock, "set_auto_hideout_state"
            ):
                self.live_search_win.auto_hideout_state_changed.connect(
                    self.live_vertical_dock.set_auto_hideout_state
                )
            if hasattr(self.live_search_win, "auto_hideout_requested"):
                self.live_search_win.auto_hideout_requested.connect(self._on_poll_auto_hideout_requested)
            if hasattr(self.live_search_win, "drop_received"):
                self.live_search_win.drop_received.connect(self._on_live_drop_received)
            if hasattr(self.live_search_win, "listing_passive_marked"):
                self.live_search_win.listing_passive_marked.connect(self._on_live_listing_passive_marked)
            if hasattr(self.live_search_win, "sound_state_changed"):
                self.live_search_win.sound_state_changed.connect(self._on_live_sound_state_changed)
            if hasattr(self.live_search_win, "unread_cleared"):
                self.live_search_win.unread_cleared.connect(self._on_live_unread_cleared)
            if hasattr(self.live_search_win, "auth_expired_detected"):
                self.live_search_win.auth_expired_detected.connect(self._on_live_auth_expired_detected)
            if hasattr(self.live_search_win, "minimize_to_vertical_dock_requested"):
                self.live_search_win.minimize_to_vertical_dock_requested.connect(
                    self._minimize_live_search_to_vertical_dock
                )
            if hasattr(self.live_search_win, "drop_alert_triggered"):
                self.live_search_win.drop_alert_triggered.connect(self._on_live_drop_alert_triggered)
            if hasattr(self.live_search_win, "ws_error_occurred"):
                self.live_search_win.ws_error_occurred.connect(
                    lambda msg, code: self._maybe_flag_api_maintenance(msg, http_status=code)
                )

        self.dashboard.shop_scan_requested.connect(self._scan_shop)
        self.dashboard.shop_audit_item_requested.connect(self._audit_single_shop_item)
        self.dashboard.shop_batch_audit_requested.connect(self._start_batch_shop_audit)
        self.dashboard.shop_batch_stop_requested.connect(self._stop_batch_shop_audit)
        self.dashboard.shop_open_overlay_requested.connect(self._open_shop_item_in_overlay)
        self.dashboard.shop_open_site_requested.connect(self._open_shop_in_browser)
        self.dashboard.shop_highlight_audit_changed.connect(self.stash_highlight.set_target_audit)
        self.dashboard.shop_highlight_toggled.connect(self._on_stash_highlight_toggled)
        self.dashboard.shop_heatmap_toggled.connect(self._on_stash_heatmap_toggled)
        self.dashboard.shop_triage_toggled.connect(self._on_stash_triage_toggled)
        self.dashboard.shop_heatmap_audits_changed.connect(self.stash_highlight.set_tab_audits)
        self.dashboard.shop_active_tab_changed.connect(self.stash_highlight.set_active_tab_name)
        self.dashboard.shop_highlight_calibrate_requested.connect(self.stash_highlight.start_calibration)
        self.dashboard.shop_highlight_context_changed.connect(self.stash_highlight.set_context_allowed)
        self.stash_highlight.calibration_saved.connect(self._on_stash_calibration_saved)

        self.dashboard.upgrade_paste_gear_requested.connect(self._paste_gear_from_clipboard)
        self.dashboard.upgrade_paste_slot_requested.connect(self._paste_gear_to_slot)
        self.dashboard.upgrade_load_sample_requested.connect(self._load_sample_gear)
        self.dashboard.upgrade_remove_gear_requested.connect(self._remove_equipped_gear)
        self.dashboard.upgrade_gear_selected.connect(self._select_equipped_gear)
        self.dashboard.upgrade_search_requested.connect(self._run_upgrade_search)
        self.dashboard.upgrade_open_trade_requested.connect(self._open_upgrade_in_browser)
        self.dashboard.upgrade_live_search_requested.connect(self._open_upgrade_live_in_browser)
        self.dashboard.upgrade_custom_search_requested.connect(self._run_custom_upgrade_search)
        self.dashboard.upgrade_custom_open_trade_requested.connect(self._open_custom_upgrade_in_browser)
        self.dashboard.upgrade_custom_live_search_requested.connect(self._open_custom_upgrade_live_in_browser)
        self.dashboard.upgrade_hideout_requested.connect(lambda lst: self._travel_to_hideout(lst, source="dashboard"))
        self.dashboard.upgrade_send_to_craft_requested.connect(self._send_item_to_craft)

        self.dashboard.craft_paste_requested.connect(self._paste_item_to_craft)
        self.dashboard.craft_load_sample_requested.connect(self._load_sample_craft_item)
        self.dashboard.craft_gear_selected.connect(self._select_equipped_gear_for_craft)
        self.dashboard.craft_options_changed.connect(self._recompute_craft_plan)
        self.dashboard.craft_send_to_upgrade_requested.connect(self._send_overlay_item_to_upgrade)
        self.dashboard.craft_refresh_prices_requested.connect(self._refresh_craft_prices)

        self.dashboard.ascendancy_search_requested.connect(self._run_ascendancy_search)
        self.dashboard.ascendancy_open_trade_requested.connect(self._open_ascendancy_in_browser)
        self.dashboard.ascendancy_live_search_requested.connect(self._open_ascendancy_live_in_browser)
        self.dashboard.ascendancy_hideout_requested.connect(lambda lst: self._travel_to_hideout(lst, source="ascendancy"))

        self.dashboard.session_tab.toggle_running_requested.connect(self._on_session_toggle_running)
        self.dashboard.session_tab.reset_requested.connect(self._on_session_reset)
        self.dashboard.session_tab.client_log_path_changed.connect(self._on_client_log_path_changed)

        self.dashboard.build_tab.enable_full_pob_sync(True)
        self.dashboard.build_tab.pob_code_import_requested.connect(self._import_pob_from_build_tab)
        self.dashboard.build_tab.preset_applied.connect(self._on_build_preset_applied)
        self.dashboard.build_tab.sync_equipped_requested.connect(self._on_build_sync_equipped)
        self.dashboard.build_tab.profile_changed.connect(self._on_build_profile_changed)

        self.dashboard.ledger_tab.craft_cost_changed.connect(self._on_ledger_craft_cost_changed)

        self.dashboard.watcher_tab.rules_changed.connect(self._on_watcher_rules_changed)
        self.dashboard.watcher_tab.open_trade_url_requested.connect(self._open_url)
        self.dashboard.watcher_tab.hideout_requested.connect(lambda lst: self._travel_to_hideout(lst, source="watcher"))
        self.dashboard.watcher_tab.toggle_running_requested.connect(self._on_watcher_toggle_running)
        self.dashboard.watcher_tab.interval_changed.connect(self._on_watcher_interval_changed)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(create_exalt_icon(), self.app)
        self.tray.setToolTip(t("app.tray.tooltip"))

        menu = QMenu()
        self._act_toggle_dash = menu.addAction(
            t("app.tray.toggle_dash", hotkey=self.config.hotkey_toggle_dashboard)
        )
        self._act_toggle_dash.triggered.connect(self.toggle_dashboard_overlay)

        self._act_shop = menu.addAction(t("app.tray.shop"))
        self._act_shop.triggered.connect(lambda: self._open_dashboard_tab_overlay(1))

        self._act_upgrade = menu.addAction(t("app.tray.upgrade"))
        self._act_upgrade.triggered.connect(lambda: self._open_dashboard_tab_overlay(2))

        self._act_craft = menu.addAction(t("app.tray.craft"))
        self._act_craft.triggered.connect(lambda: self._open_dashboard_tab_overlay(3))

        self._act_ingame_dock = menu.addAction(t("app.tray.dock"))
        self._act_ingame_dock.setCheckable(True)
        self._act_ingame_dock.setChecked(self.config.show_ingame_dock)
        self._act_ingame_dock.toggled.connect(self._toggle_ingame_dock)

        self._act_toggle_live_vdock = menu.addAction(t("app.tray.toggle_live_vdock"))
        self._act_toggle_live_vdock.setCheckable(True)
        self._act_toggle_live_vdock.setChecked(bool(self.config.show_live_vertical_dock))
        self._act_toggle_live_vdock.toggled.connect(
            lambda checked: self.set_live_vertical_dock_enabled(bool(checked))
        )

        self._act_clip = menu.addAction(t("app.tray.clip"))
        self._act_clip.triggered.connect(self._check_current_clipboard)

        self._act_quick = menu.addAction(t("app.tray.quick"))
        self._act_quick.triggered.connect(self.overlay.open_quick_search)

        self._act_refresh = menu.addAction(t("app.tray.refresh"))
        self._act_refresh.triggered.connect(lambda: self.refresh_economy(force=True, include_all=False))

        menu.addSeparator()
        self._act_whats_new = menu.addAction(t("app.tray.whats_new"))
        self._act_whats_new.triggered.connect(self.show_whats_new_dialog)

        self._act_check_updates = menu.addAction(t("app.tray.check_updates"))
        self._act_check_updates.triggered.connect(lambda: self.check_for_updates(manual=True))

        self._act_check_fork_updates = menu.addAction(t("app.tray.check_fork_updates"))
        self._act_check_fork_updates.triggered.connect(lambda: self.check_for_fork_updates(manual=True))

        menu.addSeparator()
        self._act_quit = menu.addAction(t("app.tray.quit"))
        self._act_quit.triggered.connect(self.app.quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _retranslate_tray(self) -> None:
        if not hasattr(self, "tray"):
            return
        self.tray.setToolTip(t("app.tray.tooltip"))
        self._act_toggle_dash.setText(
            t("app.tray.toggle_dash", hotkey=self.config.hotkey_toggle_dashboard)
        )
        self._act_shop.setText(t("app.tray.shop"))
        self._act_upgrade.setText(t("app.tray.upgrade"))
        self._act_craft.setText(t("app.tray.craft"))
        self._act_ingame_dock.setText(t("app.tray.dock"))
        if hasattr(self, "_act_toggle_live_vdock"):
            self._act_toggle_live_vdock.setText(t("app.tray.toggle_live_vdock"))
        self._act_clip.setText(t("app.tray.clip"))
        self._act_quick.setText(t("app.tray.quick"))
        self._act_refresh.setText(t("app.tray.refresh"))
        if hasattr(self, "_act_whats_new"):
            self._act_whats_new.setText(t("app.tray.whats_new"))
        if hasattr(self, "_act_check_updates"):
            self._act_check_updates.setText(t("app.tray.check_updates"))
        if hasattr(self, "_act_check_fork_updates"):
            self._act_check_fork_updates.setText(t("app.tray.check_fork_updates"))
        self._act_quit.setText(t("app.tray.quit"))

    def _on_language_changed(self, lang: str) -> None:
        normalized = set_language(lang)
        self.config.language = normalized
        self.config.save()
        self.overlay.retranslate_ui()
        self.dock.retranslate_ui()
        self.stash_highlight.retranslate_ui()
        self.cheatsheet.retranslate_ui()
        if hasattr(self, "live_search_win"):
            self.live_search_win.retranslate_ui()
        if hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.retranslate_ui()
        self._retranslate_tray()
        if hasattr(self, "news_client") and self.config.show_news_ticker:
            self.refresh_news(force=False)
        if self._current_craft_item is not None:
            budget, goal = self.dashboard.current_craft_options()
            self._recompute_craft_plan(self._current_craft_item, budget, goal, force_refresh=False)
        if self.dashboard._selected_gear_slot:
            opts = self.dashboard.current_upgrade_options()
            self._select_equipped_gear(
                self.dashboard._selected_gear_slot,
                opts.min_gain_pct,
                opts.primary_metric,
            )
        self._push_session_ui()

    def _compute_build_ok(self) -> bool | None:
        prof = self._build_profile
        has_data = bool(
            prof.fire_res
            or prof.cold_res
            or prof.lightning_res
            or prof.chaos_res
            or prof.spirit_total
        )
        if not has_data:
            return None
        pen = int(prof.map_ele_penalty)
        ele_ok = (
            (int(prof.fire_res) + pen) >= int(prof.target_fire_res)
            and (int(prof.cold_res) + pen) >= int(prof.target_cold_res)
            and (int(prof.lightning_res) + pen) >= int(prof.target_lightning_res)
        )
        # PoE 2 1.0: Chaos resistance has 0% map penalty
        chaos_ok = int(prof.chaos_res) >= int(prof.target_chaos_res)
        spirit_ok = int(prof.spirit_total) >= int(prof.spirit_reserved)
        return bool(ele_ok and chaos_ok and spirit_ok)

    def _format_timer_mmss(self, seconds: float) -> str:
        total = max(0, int(seconds))
        mins, secs = divmod(total, 60)
        return f"{mins:02d}:{secs:02d}"

    def _push_session_ui(self) -> None:
        div_rate = 0.0
        chaos_rate = 0.0
        if self._shop_rates is not None:
            if self._shop_rates.exalted_per_divine > 0:
                div_rate = float(self._shop_rates.exalted_per_divine)
            if self._shop_rates.exalted_per_chaos > 0:
                chaos_rate = float(self._shop_rates.exalted_per_chaos)
        if div_rate <= 0 or chaos_rate <= 0:
            try:
                active_lg = self._shop_league or self.economy.resolve_league(self.config.league)
                rt = self.economy.get_rates(active_lg)
                if rt is not None:
                    if div_rate <= 0 and rt.exalted_per_divine > 0:
                        div_rate = float(rt.exalted_per_divine)
                    if chaos_rate <= 0 and rt.exalted_per_chaos > 0:
                        chaos_rate = float(rt.exalted_per_chaos)
            except Exception:
                pass
        if div_rate > 0:
            self._session_tracker.set_divine_rate(div_rate)
        snap = self._session_tracker.snapshot()
        resolved_log = self._client_log_tailer.resolved_path()
        log_str = str(resolved_log) if resolved_log is not None else (self.config.client_log_path or "")
        self.dashboard.session_tab.update_snapshot(snap, log_path=log_str)
        if div_rate > 0:
            self.dashboard.session_tab.set_div_rate(div_rate)
        map_timer = self._format_timer_mmss(snap.active_map_elapsed_s) if snap.active_map_name else ""
        if snap.active_map_name:
            zone_state = ""
        elif snap.current_in_hideout:
            zone_state = "hideout"
        elif snap.current_in_town:
            zone_state = "town"
        else:
            zone_state = "idle"
        show_ho = snap.is_running or snap.elapsed_s > 0 or snap.maps_completed > 0
        self.dock.update_hud_telemetry(
            div_rate=div_rate,
            map_timer_text=map_timer,
            maps_per_hr=snap.maps_per_hour if snap.maps_per_hour > 0 else None,
            last_sale_text=self._session_last_sale_text,
            chaos_rate=chaos_rate,
            zone_state=zone_state,
            hideout_pct=snap.hideout_pct if show_ho else None,
            deaths=snap.deaths,
            div_per_hr=snap.div_per_hour if snap.div_per_hour > 0 else None,
            build_ok=self._compute_build_ok(),
            watcher_hits=len(self._watcher.hits),
        )

    def _poll_session_tick(self) -> None:
        if self._shutting_down:
            return
        try:
            events = self._client_log_tailer.poll()
            if events:
                for ev in events:
                    if getattr(ev, "kind", "") == "server_notice":
                        self._handle_client_log_server_notice(ev)
                    elif (
                        getattr(ev, "kind", "") == "level_up"
                        and getattr(ev, "char_name", "")
                        and getattr(ev, "area_level", None)
                    ):
                        self._handle_client_log_level_up(ev)
                self._session_tracker.ingest_events(events)
        except Exception as exc:
            logger.debug("Session log poll failed: %s", exc)
        if self._active_live_notice is not None and self._active_live_notice.expires_at > 0:
            if time.time() >= self._active_live_notice.expires_at:
                self._active_live_notice = None
                self._sync_maintenance_ui()
        self._push_session_ui()

    def _on_session_toggle_running(self, run: bool) -> None:
        if run:
            self._session_tracker.start()
        else:
            self._session_tracker.pause()
        self._push_session_ui()

    def _on_session_reset(self) -> None:
        self._session_tracker.reset()
        self._session_last_sale_text = ""
        self._push_session_ui()

    def _on_client_log_path_changed(self, path: str) -> None:
        cleaned = (path or "").strip()
        self.config.client_log_path = cleaned
        self.config.save()
        if hasattr(self.dashboard, "client_log_edit"):
            self.dashboard.client_log_edit.blockSignals(True)
            self.dashboard.client_log_edit.setText(cleaned)
            self.dashboard.client_log_edit.blockSignals(False)
        self._client_log_tailer.set_path(cleaned or None, seek_end=True)
        self._push_session_ui()

    def _on_build_preset_applied(self, preset_key: str) -> None:
        key = (preset_key or "custom").strip() or "custom"
        self.config.active_build_preset = key
        self.config.save()
        self._build_profile.preset_key = key
        preset = BUILD_PRESETS.get(key)
        if preset is not None and key != "custom" and not self._build_profile.has_dna():
            self._build_profile.damage_types = list(preset.damage_types)
            self._build_profile.playstyle_tags = list(preset.playstyle_tags)
            self._build_profile.defence_layers = list(preset.defence_layers)
            self.dashboard.build_tab.set_profile(self._build_profile, emit_signal=False)
        save_build_profile(self._build_profile)
        self.overlay.set_build_profile(self._build_profile)
        self.dashboard.set_craft_build_profile(self._build_profile)
        self.dashboard.set_endgame_build_profile(self._build_profile)
        self.dashboard.filter_tab.set_preset_key(key)
        if preset is not None and preset.regex_chips:
            self.dashboard.regex_tab.set_selected_keys(list(preset.regex_chips))
        self._push_session_ui()
        if self._current_craft_item is not None and self.dashboard.current_craft_direction_mode() == "build":
            self._recompute_craft_plan(self._current_craft_item, *self.dashboard.current_craft_options())

    def _on_build_sync_equipped(self) -> None:
        gear = self.gear_store.load_all()
        updated = aggregate_equipped_profile(gear, base=self._build_profile)
        self._build_profile = updated
        save_build_profile(self._build_profile)
        self.dashboard.build_tab.set_profile(self._build_profile, emit_signal=False)
        self.overlay.set_build_profile(self._build_profile)
        self.dashboard.set_craft_build_profile(self._build_profile)
        self.dashboard.set_endgame_build_profile(self._build_profile)
        self._push_session_ui()
        if self._current_craft_item is not None and self.dashboard.current_craft_direction_mode() == "build":
            self._recompute_craft_plan(self._current_craft_item, *self.dashboard.current_craft_options())

    def _on_build_profile_changed(self, profile: object) -> None:
        if not isinstance(profile, BuildProfile):
            return
        self._build_profile = profile
        if self.config.active_build_preset != profile.preset_key:
            self.config.active_build_preset = profile.preset_key
            self.config.save()
        save_build_profile(profile)
        self.overlay.set_build_profile(profile)
        self.dashboard.set_craft_build_profile(profile)
        self.dashboard.set_endgame_build_profile(profile)
        self.dashboard.filter_tab.set_preset_key(profile.preset_key)
        self._push_session_ui()
        if self._current_craft_item is not None and self.dashboard.current_craft_direction_mode() == "build":
            self._recompute_craft_plan(self._current_craft_item, *self.dashboard.current_craft_options())

    def _open_cheatsheet(self, section: str = "", query: str = "") -> None:
        self.cheatsheet.open_section(section, query)

    def _open_watcher_overlay(self) -> None:
        if not self.dashboard.is_overlay_mode() and self.config.dashboard_overlay_mode:
            self.dashboard.set_overlay_mode(True, opacity=self.config.dashboard_opacity)
        self.dashboard.open_watcher_tab()

    def _refresh_ledger(self, sold_events: list[Any], rates: CurrencyRates | None) -> None:
        self._last_sold_events = list(sold_events)
        summary = compute_profit_ledger(self._last_sold_events, rates)
        self.dashboard.ledger_tab.set_ledger(self._last_sold_events, summary)

    def _on_ledger_craft_cost_changed(self, listing_id: str, cost_ex: float) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        acct = self.config.account_name
        cost_val = float(cost_ex) if cost_ex > 0 else None
        self.shop_tracker.update_sale_craft_cost(league, acct, listing_id, cost_val)
        for ev in self._last_sold_events:
            if getattr(ev, "listing_id", "") == listing_id and hasattr(ev, "craft_cost_exalted"):
                ev.craft_cost_exalted = cost_val
                break
        rates = self._shop_rates or self.economy.get_rates(league)
        self._refresh_ledger(self._last_sold_events, rates)

    def _on_stash_highlight_toggled(self, enabled: bool) -> None:
        self.config.stash_highlight_enabled = bool(enabled)
        self.config.save()
        self.stash_highlight.set_enabled(bool(enabled))

    def _on_stash_heatmap_toggled(self, enabled: bool) -> None:
        self.config.stash_heatmap_enabled = bool(enabled)
        self.config.save()
        self.stash_highlight.set_heatmap_enabled(bool(enabled))

    def _refresh_triage_map(self) -> None:
        results = triage_items(self._last_shop_audits)
        self.stash_highlight.set_triage_map(triage_map_by_id(results))

    def _on_stash_triage_toggled(self, enabled: bool) -> None:
        if enabled:
            self._refresh_triage_map()
        self.stash_highlight.set_triage_enabled(bool(enabled))

    def _on_watcher_rules_changed(self) -> None:
        new_rules = self.dashboard.watcher_tab.get_rules()
        new_ids = {r.rule_id for r in new_rules}
        for existing in list(self._watcher.rules):
            if existing.rule_id not in new_ids:
                self._watcher.remove_rule(existing.rule_id)
        for rule in new_rules:
            if self._watcher.get_rule(rule.rule_id) is None:
                self._watcher.add_rule(rule)
            else:
                self._watcher.set_rule_enabled(rule.rule_id, rule.enabled)
        try:
            self._watcher.save()
        except Exception as exc:
            logger.debug("Could not persist watcher rules: %s", exc)
        # If hits were cleared from UI, sync watcher hits count to Mini-HUD
        if not getattr(self.dashboard.watcher_tab, "_hits", None):
            self._watcher.clear_hits()
        self._push_session_ui()

    def _on_watcher_toggle_running(self, run: bool) -> None:
        self.config.watcher_enabled = bool(run)
        self.config.save()
        if hasattr(self.dashboard, "watcher_enabled_chk"):
            self.dashboard.watcher_enabled_chk.blockSignals(True)
            self.dashboard.watcher_enabled_chk.setChecked(bool(run))
            self.dashboard.watcher_enabled_chk.blockSignals(False)
        self.dashboard.watcher_tab.set_running(bool(run))
        if run:
            self._watcher_timer.start()
        else:
            self._watcher_timer.stop()

    def _on_watcher_interval_changed(self, interval_s: int) -> None:
        clamped = clamp_poll_interval(interval_s)
        self.config.watcher_interval_s = clamped
        self.config.save()
        if hasattr(self.dashboard, "watcher_interval_spin"):
            self.dashboard.watcher_interval_spin.blockSignals(True)
            self.dashboard.watcher_interval_spin.setValue(clamped)
            self.dashboard.watcher_interval_spin.blockSignals(False)

    def _poll_watcher_tick(self) -> None:
        if self._shutting_down or not self.config.watcher_enabled or self._watcher_in_flight:
            return
        due = self._watcher.due_rules(time.time())
        if not due:
            return
        rule = due[0]
        if not rule.query_payload:
            return
        league = rule.league or self._shop_league or self.economy.resolve_league(self.config.league)
        rates = self._shop_rates or self.economy.get_rates(league)
        if rates is None:
            return
        if self.trade.limiter.remaining_wait("search", background=True) > 0.0:
            return
        self._watcher_in_flight = True

        def _task() -> TradeSearchResult:
            return self.trade.search_and_fetch(
                league,
                rule.query_payload,
                rates,
                max_listings=10,
                exclude_account=self.config.account_name,
                background=True,
            )

        def _done(result: TradeSearchResult) -> None:
            self._watcher_in_flight = False
            if self._shutting_down:
                return
            new_hits = self._watcher.record_poll_result(rule.rule_id, result, time.time())
            try:
                self._watcher.save()
            except Exception as exc:
                logger.debug("Could not persist watcher state: %s", exc)
            self.dashboard.watcher_tab.set_rules(self._watcher.rules)
            self.dashboard.watcher_tab.set_hits(self._watcher.hits)
            if new_hits:
                best_ex = max((float(h.listing.exalted_value or 0.0) for h in new_hits), default=0.0)
                tier = max(
                    1,
                    classify_value_tier(
                        best_ex,
                        rates,
                        mid_ex=self.config.alerts_mid_exalted,
                        high_div=self.config.alerts_high_divines,
                    ),
                )
                play_value_chime(tier, enabled=self.config.alerts_enabled)
                self._push_session_ui()

        def _err(msg: str) -> None:
            self._watcher_in_flight = False
            logger.debug("Watcher poll failed for rule %s: %s", rule.rule_id, msg)

        self._spawn(_task, _done, _err)

    def _lookup_equipped_for_item(self, item: ParsedItem) -> tuple[str, ParsedItem] | None:
        gear = self.gear_store.load_all()
        if not gear:
            return None
        slot = infer_gear_slot(item, existing_slots=None)
        if slot == "Diğer Ekipman":
            return None
        if slot in gear:
            return (slot, gear[slot])
        if slot == "Yüzük 1":
            for alt in ("Yüzük 2", "Yüzük 3"):
                if alt in gear:
                    return (alt, gear[alt])
        if slot == "Tılsım 1":
            for alt in ("Tılsım 2", "Tılsım 3", "Tılsım 4", "Tılsım 5", "Tılsım 6"):
                if alt in gear:
                    return (alt, gear[alt])
        return None

    def _on_quick_reply_requested(self, text: str) -> None:
        if not self.config.chat_macros_enabled:
            return
        clip = self.app.clipboard()
        send_quick_reply_preset(
            text,
            overlay_hwnds=self._known_overlay_hwnds(),
            get_clipboard=clip.text,
            set_clipboard=clip.setText,
        )

    def _on_stash_calibration_saved(self, rect: list[int], grid_size: int) -> None:
        self.config.stash_highlight_rect = [int(v) for v in rect[:4]]
        self.config.stash_highlight_grid = 24 if int(grid_size) >= 24 else 12
        self.config.save()
        w, h = self.config.stash_highlight_rect[2], self.config.stash_highlight_rect[3]
        self.dashboard.set_shop_status(
            t("dash.shop.hl.cal_saved", w=w, h=h, g=self.config.stash_highlight_grid),
            kind="success",
        )

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.show_dashboard()

    def _register_hotkeys(self) -> None:
        bindings = {
            self.HK_PRICE_CHECK: self.config.hotkey_price_check,
            self.HK_OPEN_TRADE: self.config.hotkey_open_trade,
            self.HK_QUICK_SEARCH: self.config.hotkey_quick_search,
            self.HK_TOGGLE_DASHBOARD: self.config.hotkey_toggle_dashboard,
            self.HK_HIDEOUT: self.config.hotkey_hideout,
        }
        self.dock.set_hotkey_label(self.config.hotkey_toggle_dashboard)
        if hasattr(self, "_act_toggle_dash"):
            self._act_toggle_dash.setText(
                t("app.tray.toggle_dash", hotkey=self.config.hotkey_toggle_dashboard)
            )
        hwnd = int(self._hotkey_sink.winId()) if IS_WINDOWS else None
        results = self.hotkey_filter.register_all(bindings, hwnd=hwnd)
        self._failed_hotkeys = [bindings[hid] for hid, ok in results.items() if not ok]
        if IS_WINDOWS and self._failed_hotkeys:
            warn_msg = t("app.warn.hotkey_conflict", keys=", ".join(self._failed_hotkeys))
            self.dashboard.ticker_lbl.setText(warn_msg)
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray.showMessage("PoE2 Exalt Overlay", warn_msg, QSystemTrayIcon.MessageIcon.Warning, 5000)

    def _spawn(self, fn: Callable[[], Any], on_done: Callable[[Any], None], on_err: Callable[[str], None] | None = None) -> None:
        worker = _AsyncWorker(fn)
        self._active_workers.add(worker)

        def _cleanup_done(res: Any) -> None:
            self._active_workers.discard(worker)
            if self._shutting_down:
                return
            on_done(res)

        def _cleanup_err(msg: str) -> None:
            self._active_workers.discard(worker)
            if self._shutting_down:
                return
            if on_err:
                on_err(msg)
            else:
                logger.warning("Background worker failed: %s", msg)

        worker.signals.finished.connect(_cleanup_done)
        worker.signals.failed.connect(_cleanup_err)
        QThreadPool.globalInstance().start(worker)

    def _known_overlay_hwnds(self) -> set[int]:
        hwnds: set[int] = set()
        for win in (
            self.overlay,
            self.dashboard,
            self.dock,
            getattr(self, "live_vertical_dock", None),
        ):
            if win is not None and (win.windowHandle() is not None or win is self.overlay):
                hwnds.add(int(win.winId()))
        return hwnds

    def start(
        self,
        show_dashboard: bool | None = None,
        demo_text: str | None = None,
        updated_from: str = "",
        check_updates: bool = True,
        show_whats_new: bool = True,
    ) -> None:
        should_show = self.config.show_dashboard_on_start if show_dashboard is None else show_dashboard
        if should_show:
            self.show_dashboard()
        self._sync_dock_visibility()
        self._sync_live_vertical_dock_visibility()
        self.refresh_economy(force=False, include_all=False)
        self._reconfigure_char_sync_timer()
        should_init_char_sync = (
            self.poe_oauth.is_authenticated and int(self.config.char_sync_interval_min or 0) > 0
        ) or (not self.poe_oauth.is_authenticated and self._has_zero_client_id_char_sources())
        if should_init_char_sync:
            if self._char_sync_init_timer is not None:
                self._char_sync_init_timer.stop()
            ctimer = QTimer(self)
            ctimer.setSingleShot(True)
            ctimer.timeout.connect(
                lambda: self.refresh_poe2_character_list(auto_sync_selected=True, background=True)
            )
            self._char_sync_init_timer = ctimer
            ctimer.start(1800 if self.poe_oauth.is_authenticated else 350)
        if hasattr(self, "news_client") and (
            self.config.show_news_ticker or self.config.maintenance_alerts_enabled
        ):
            if self._news_init_timer is not None:
                self._news_init_timer.stop()
            ntimer = QTimer(self)
            ntimer.setSingleShot(True)
            ntimer.timeout.connect(lambda: self.refresh_news(force=False))
            self._news_init_timer = ntimer
            ntimer.start(1200)
            if hasattr(self, "_news_timer") and not self._news_timer.isActive():
                self._news_timer.start()
        if (self.config.poesessid or "").strip():
            if self._poesessid_init_timer is not None:
                self._poesessid_init_timer.stop()
            ptimer = QTimer(self)
            ptimer.setSingleShot(True)
            ptimer.timeout.connect(
                lambda: self.verify_poesessid_async(None, force=False, user_initiated=False)
            )
            self._poesessid_init_timer = ptimer
            ptimer.start(2500)
        if hasattr(self, "_poesessid_health_timer") and not self._poesessid_health_timer.isActive():
            self._poesessid_health_timer.start()
        if demo_text:
            self.check_clipboard_text(demo_text, None)
            return

        if show_whats_new and (
            bool(updated_from)
            or (self.config.show_whats_new and self.config.last_seen_version != __version__)
        ):
            if self._whats_new_timer is not None:
                self._whats_new_timer.stop()
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self.show_whats_new_dialog(updated_from=updated_from))
            self._whats_new_timer = timer
            timer.start(350)

        if check_updates and self.config.auto_check_fork_updates:
            if self._fork_update_check_timer is not None:
                self._fork_update_check_timer.stop()
            ftimer = QTimer(self)
            ftimer.setSingleShot(True)
            ftimer.timeout.connect(lambda: self.check_for_fork_updates(manual=False))
            self._fork_update_check_timer = ftimer
            ftimer.start(2500)

        if check_updates and self.config.auto_check_updates:
            if self._update_check_timer is not None:
                self._update_check_timer.stop()
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self.check_for_updates(manual=False))
            self._update_check_timer = timer
            timer.start(4000)

    def show_dashboard(self, tab_index: int | None = None) -> None:
        if tab_index is not None and 0 <= tab_index < self.dashboard.tabs.count():
            self.dashboard.tabs.setCurrentIndex(tab_index)

        if self.dashboard.is_overlay_mode() and IS_WINDOWS:
            fg_hwnd, fg_title = get_foreground_window_info()
            my_hwnds = self._known_overlay_hwnds()
            if fg_hwnd and fg_hwnd not in my_hwnds and is_poe2_title(fg_title):
                self._game_hwnd_to_restore = fg_hwnd
            elif not self._game_hwnd_to_restore:
                poe_hwnd = find_poe2_hwnd()
                if poe_hwnd:
                    self._game_hwnd_to_restore = poe_hwnd

        self.dashboard.show()
        self.dashboard.raise_()
        self.dashboard.activateWindow()
        if self.dashboard.is_overlay_mode() and IS_WINDOWS:
            bring_window_to_front(int(self.dashboard.winId()), topmost=True)
        self._sync_dock_visibility()
        self._sync_live_vertical_dock_visibility()

    def toggle_dashboard_overlay(self) -> None:
        if self.dashboard.isVisible() and not self.dashboard.isMinimized():
            if self.dashboard.is_overlay_mode():
                self.dashboard.hide_to_game()
            else:
                self.dashboard.hide()
                self._sync_dock_visibility()
                self._sync_live_vertical_dock_visibility()
        else:
            if not self.dashboard.is_overlay_mode() and self.config.dashboard_overlay_mode:
                self.dashboard.set_overlay_mode(True, opacity=self.config.dashboard_opacity)
            self.show_dashboard()

    def _open_dashboard_tab_overlay(self, tab_code: int) -> None:
        if not self.dashboard.is_overlay_mode() and self.config.dashboard_overlay_mode:
            self.dashboard.set_overlay_mode(True, opacity=self.config.dashboard_opacity)
        self.dashboard.navigate_logical_tab(tab_code)
        self.show_dashboard()

    # --- PoE 2 Official GGG OAuth 2.1 & PoB2 Code Character Sync ---

    def _has_zero_client_id_char_sources(self) -> bool:
        return bool(self.poe_oauth.store.load_pob_characters())

    def _restore_cached_oauth_into_ui(self) -> None:
        if self._cached_char_list:
            self.dashboard.set_character_list(
                self._cached_char_list,
                selected_league=self.config.selected_char_league,
                selected_name=self.config.selected_char_name,
            )
        if self._synced_character is not None:
            self.dashboard.set_synced_character(self._synced_character)
        self.dashboard.set_oauth_state(
            self.poe_oauth.is_authenticated,
            username=self.poe_oauth.tokens.username,
        )
        self._update_dock_character_badge()

    def _update_dock_character_badge(self) -> None:
        ch = self._synced_character
        if ch is not None and ch.name:
            self.dock.set_character_badge(
                ch.name,
                ch.level,
                ch.ascendancy_class or ch.char_class,
                show=self.config.hud_show_character,
            )
        else:
            self.dock.set_character_badge("", 0, "", show=self.config.hud_show_character)

    def _reconfigure_char_sync_timer(self) -> None:
        mins = int(getattr(self.config, "char_sync_interval_min", 30) or 0)
        can_auto = self.poe_oauth.is_authenticated
        if mins in VALID_CHAR_SYNC_INTERVALS and mins > 0 and can_auto:
            self._char_sync_timer.setInterval(mins * 60 * 1000)
            if not self._char_sync_timer.isActive():
                self._char_sync_timer.start()
        else:
            if self._char_sync_timer.isActive():
                self._char_sync_timer.stop()

    def _on_auto_char_sync_tick(self) -> None:
        if self._shutting_down or self._char_sync_in_flight:
            return
        if not self.poe_oauth.is_authenticated:
            return
        target = (self.config.selected_char_name or "").strip()
        if target and not target.lower().startswith("pob:"):
            self.sync_poe2_character(target, background=True)
        else:
            self.refresh_poe2_character_list(auto_sync_selected=True, background=True)

    def _restore_oauth_dashboard_topmost(self) -> None:
        if self._oauth_lowered_topmost:
            self._oauth_lowered_topmost = False
            if IS_WINDOWS and self.dashboard.isVisible() and self.dashboard.is_overlay_mode():
                set_window_topmost(int(self.dashboard.winId()), True)

    def _start_oauth_login(self) -> None:
        if self._char_sync_in_flight:
            return
        cid = (self.config.oauth_client_id or "").strip()
        if is_oauth_client_pending_approval(cid):
            self.dashboard.set_oauth_status(t("char.oauth.beta_badge"), color="#F3CA63")
            box = QMessageBox(self.dashboard)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle(t("char.oauth.pending_dialog_title"))
            box.setText(t("char.oauth.pending_dialog_body"))
            use_ninja_btn = box.addButton(
                t("char.oauth.pending_use_ninja"),
                QMessageBox.ButtonRole.AcceptRole,
            )
            box.addButton(QMessageBox.StandardButton.Close)
            box.setDefaultButton(use_ninja_btn)
            box.exec()
            if box.clickedButton() == use_ninja_btn:
                self.refresh_poe2_character_list(auto_sync_selected=True, background=False)
            return
        redir = (self.config.oauth_redirect_uri or "http://127.0.0.1:45678/callback").strip()
        self.poe_oauth.configure(client_id=cid, redirect_uri=redir)
        self.config.save()

        self._oauth_login_seq += 1
        seq = self._oauth_login_seq
        self._pending_oauth_url = ""
        self._char_sync_in_flight = True
        self.dashboard.set_char_sync_busy(True)
        self.dashboard.set_oauth_waiting_browser(True, "")
        self.dashboard.set_oauth_status(t("char.oauth.waiting_browser"), color="#F3CA63")

        def _oauth_worker() -> None:
            try:
                self.poe_oauth.run_interactive_pkce_login(
                    lambda auth_url: self._oauth_auth_url_ready_sig.emit(seq, auth_url)
                )
                prof_name = ""
                try:
                    prof = self.poe_oauth.fetch_profile(background=False)
                    prof_name = str(prof.get("name") or "").strip()
                except Exception as exc:
                    logger.debug("OAuth profile lookup skipped/failed: %s", exc)
                chars = self.poe_oauth.list_poe2_characters(background=False)
                self._oauth_login_done_sig.emit(seq, (prof_name or self.poe_oauth.tokens.username, chars))
            except Exception as exc:
                self._oauth_login_err_sig.emit(seq, str(exc))

        threading.Thread(target=_oauth_worker, name=f"poe2-oauth-pkce-{seq}", daemon=True).start()

    def _on_oauth_auth_url_ready(self, seq: int, auth_url: str) -> None:
        if self._shutting_down or seq != self._oauth_login_seq or not self._char_sync_in_flight:
            return
        self._pending_oauth_url = (auth_url or "").strip()
        self.dashboard.set_oauth_waiting_browser(True, self._pending_oauth_url)
        # Keep Dashboard open on Settings, but temporarily drop Always-On-Top on Windows
        # so the user's web browser opens cleanly in front of Kontrol Paneli.
        if IS_WINDOWS and self.dashboard.isVisible() and self.dashboard.is_overlay_mode():
            set_window_topmost(int(self.dashboard.winId()), False)
            self._oauth_lowered_topmost = True

        if "_open_url" in self.__dict__:
            self._open_url(self._pending_oauth_url)
            opened = True
        else:
            opened = self._launch_url(self._pending_oauth_url)

        if not opened and self._pending_oauth_url:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(self._pending_oauth_url)
            self.dashboard.set_oauth_status(t("char.oauth.url_opened_copied"), color="#F3CA63")

    def _reopen_or_copy_oauth_url(self) -> None:
        url = (self._pending_oauth_url or "").strip()
        if not url:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(url)
        if "_open_url" in self.__dict__:
            self._open_url(url)
        else:
            self._launch_url(url)
        self.dashboard.set_oauth_status(t("char.oauth.url_opened_copied"), color="#F3CA63")

    def _cancel_oauth_login(self) -> None:
        if not self._char_sync_in_flight:
            return
        self._oauth_login_seq += 1
        self._pending_oauth_url = ""
        self.poe_oauth.cancel_login()
        self._char_sync_in_flight = False
        self._restore_oauth_dashboard_topmost()
        self.dashboard.set_char_sync_busy(False)
        self.dashboard.set_oauth_state(
            self.poe_oauth.is_authenticated,
            username=self.poe_oauth.tokens.username,
            status_message=t("char.oauth.cancelled"),
            status_color="#9DA7BE",
        )

    def _on_oauth_login_done(self, seq: int, res: object) -> None:
        if self._shutting_down or seq != self._oauth_login_seq:
            return
        self._pending_oauth_url = ""
        self._char_sync_in_flight = False
        self._restore_oauth_dashboard_topmost()
        self.dashboard.set_char_sync_busy(False)
        uname, chars = res  # type: ignore[misc]
        self._cached_char_list = list(chars)
        if uname and not self.config.account_name.strip():
            self.config.account_name = uname
            self.dashboard.account_name_edit.setText(uname)
            self.dashboard.shop_account_edit.setText(uname)
        self.dashboard.set_oauth_state(True, username=uname)
        self.dashboard.set_character_list(
            chars,
            selected_league=self.config.selected_char_league,
            selected_name=self.config.selected_char_name,
        )
        self.config.save()
        self._reconfigure_char_sync_timer()
        sel_name = (self.config.selected_char_name or "").strip()
        if sel_name:
            self.sync_poe2_character(sel_name, background=False)

    def _on_oauth_login_err(self, seq: int, msg: str) -> None:
        if self._shutting_down or seq != self._oauth_login_seq:
            return
        self._pending_oauth_url = ""
        self._char_sync_in_flight = False
        self._restore_oauth_dashboard_topmost()
        self.dashboard.set_char_sync_busy(False)
        err_msg = msg
        if "invalid_client" in (msg or "").lower():
            err_msg = t(
                "char.sync.err_unapproved_cid",
                cid=(self.config.oauth_client_id or "").strip() or "?",
            )
        self.dashboard.set_oauth_state(
            self.poe_oauth.is_authenticated,
            username=self.poe_oauth.tokens.username,
            status_message=err_msg,
            status_color="#F46060",
        )

    def _logout_oauth(self) -> None:
        if self._char_sync_in_flight:
            self._cancel_oauth_login()
        self.poe_oauth.logout()
        self._reconfigure_char_sync_timer()
        self.dashboard.set_oauth_state(False)

    def _resolve_live_client_character(self) -> DetectedClientCharacter | None:
        detected: DetectedClientCharacter | None = None
        try:
            detected = get_latest_client_character(self.config.client_log_path)
        except Exception as exc:
            logger.debug("Live Client.txt character detection failed: %s", exc)
        prev = self._live_client_char
        if detected is None:
            return prev
        if prev is None:
            self._live_client_char = detected
            return detected
        if _norm_char_key(prev.name) == _norm_char_key(detected.name):
            if detected.level > prev.level or (
                detected.level == prev.level and detected.timestamp > prev.timestamp
            ):
                winner = detected
                fallback_cls = prev.char_class
            else:
                winner = prev
                fallback_cls = detected.char_class
            if not winner.char_class and fallback_cls:
                winner = DetectedClientCharacter(
                    name=winner.name,
                    char_class=fallback_cls,
                    level=winner.level,
                    timestamp=winner.timestamp,
                    log_path=winner.log_path,
                )
        else:
            if detected.timestamp > prev.timestamp:
                winner = detected
            else:
                winner = prev
        self._live_client_char = winner
        return winner

    def _on_manual_char_sync_requested(self, char_name: str) -> None:
        self._manual_char_selection = True
        self.sync_poe2_character(char_name, background=False)

    def _handle_client_log_level_up(self, ev: Any) -> None:
        cname = str(getattr(ev, "char_name", "") or "").strip()
        raw_lvl = getattr(ev, "area_level", None)
        if not cname or raw_lvl is None:
            return
        try:
            lvl = int(raw_lvl)
        except (TypeError, ValueError):
            return
        if lvl <= 0:
            return
        ccls = str(getattr(ev, "char_class", "") or "").strip()
        cname_key = _norm_char_key(cname)
        prev_live = self._live_client_char
        if not ccls and prev_live is not None and _norm_char_key(prev_live.name) == cname_key:
            ccls = prev_live.char_class
        try:
            resolved_log_path = str(self._client_log_tailer.resolved_path() or "")
        except Exception:
            resolved_log_path = ""
        self._live_client_char = DetectedClientCharacter(
            name=cname,
            char_class=ccls,
            level=lvl,
            timestamp=float(getattr(ev, "timestamp", 0.0) or 0.0),
            log_path=resolved_log_path,
        )
        if (
            self._synced_character is not None
            and _norm_char_key(self._synced_character.name) == cname_key
        ):
            if lvl > self._synced_character.level:
                self._synced_character.level = lvl
                self.config.character_level = max(0, min(100, lvl))
                self.dashboard.char_level_spin.blockSignals(True)
                self.dashboard.char_level_spin.setValue(self.config.character_level)
                self.dashboard.char_level_spin.blockSignals(False)
                self.dashboard.upg_max_lvl_spin.blockSignals(True)
                self.dashboard.upg_max_lvl_spin.setValue(self.config.character_level)
                self.dashboard.upg_max_lvl_spin.blockSignals(False)
                for ch in self._cached_char_list:
                    if _norm_char_key(getattr(ch, "name", "")) == cname_key:
                        ch.level = max(int(getattr(ch, "level", 0) or 0), lvl)
                        break
                if self._cached_char_list:
                    self.dashboard.set_character_list(
                        self._cached_char_list,
                        selected_league=self.config.selected_char_league,
                        selected_name=self.config.selected_char_name,
                    )
                self.dashboard.set_synced_character(self._synced_character)
                self._update_dock_character_badge()
                try:
                    self.poe_oauth.store.save_synced_character(self._synced_character)
                    if self.poe_oauth.store.get_pob_character(self._synced_character.name) is not None:
                        self.poe_oauth.store.save_pob_character(
                            self._synced_character,
                            self._build_profile,
                        )
                except Exception as exc:
                    logger.debug("Failed to persist live character level update: %s", exc)
        else:
            pob_snap = self.poe_oauth.store.get_pob_character(cname)
            if pob_snap is not None:
                pob_ch, pob_prof = pob_snap
                if lvl > pob_ch.level:
                    pob_ch.level = lvl
                    try:
                        self.poe_oauth.store.save_pob_character(pob_ch, pob_prof)
                    except Exception:
                        pass
            self._manual_char_selection = False
            self.refresh_poe2_character_list(auto_sync_selected=True, background=True)

    def refresh_poe2_character_list(
        self,
        *,
        auto_sync_selected: bool = True,
        background: bool = False,
    ) -> None:
        if self._shutting_down or self._char_sync_in_flight:
            return
        if not background and hasattr(self, "dashboard"):
            self.dashboard.sync_char_inputs_to_config()
        is_auth = self.poe_oauth.is_authenticated
        acct = (self.config.account_name or "").strip()
        local_dir = str(getattr(self.config, "local_builds_dir", "") or "").strip()
        fallback_league = self.config.league or "Standard"
        prev_char_keys = {
            _norm_char_key(getattr(c, "name", ""))
            for c in self._cached_char_list
            if getattr(c, "name", "")
        }
        self._char_sync_in_flight = True
        if not background:
            self.dashboard.set_char_sync_busy(True)

        def _task() -> list[PoECharacterSummary]:
            if is_auth and not self.poe_oauth.tokens.username:
                try:
                    self.poe_oauth.fetch_profile(background=background)
                except Exception:
                    pass
            client_char = self._resolve_live_client_character()
            return self.poe_oauth.list_characters_auto(
                account_name=acct,
                local_builds_dir=local_dir,
                force_refresh=not background,
                client_log_char=client_char,
                fallback_league=fallback_league,
                background=background,
            )

        def _done(chars: list[PoECharacterSummary]) -> None:
            self._char_sync_in_flight = False
            self.dashboard.set_char_sync_busy(False)
            self._cached_char_list = list(chars)

            cur_ch = next((c for c in chars if getattr(c, "current", False)), None)
            cur_key = _norm_char_key(cur_ch.name) if cur_ch is not None else ""
            should_auto_switch = False
            if cur_ch is not None and cur_key:
                synced_key = _norm_char_key(
                    self._synced_character.name if self._synced_character else ""
                )
                if not (self.config.selected_char_name or "").strip():
                    should_auto_switch = True
                elif cur_key not in prev_char_keys:
                    should_auto_switch = True
                elif self._last_auto_current_char_key and cur_key != self._last_auto_current_char_key:
                    should_auto_switch = True
                elif not self._manual_char_selection and cur_key != synced_key:
                    should_auto_switch = True
            if cur_key:
                self._last_auto_current_char_key = cur_key
            if should_auto_switch and cur_ch is not None:
                cur_ident = (
                    cur_ch.id
                    if cur_ch.id.startswith(("pob:", "local:", "ninja:", "client:"))
                    else cur_ch.name
                )
                self.config.selected_char_name = cur_ident
                if (
                    self.config.selected_char_league
                    and (cur_ch.league or "") != self.config.selected_char_league
                ):
                    self.config.selected_char_league = cur_ch.league or ""
                self._manual_char_selection = False

            self.dashboard.set_character_list(
                chars,
                selected_league=self.config.selected_char_league,
                selected_name=self.config.selected_char_name,
            )
            if self.poe_oauth.is_authenticated:
                uname = self.poe_oauth.tokens.username
                if uname and not self.config.account_name.strip():
                    self.config.account_name = uname
                    self.dashboard.account_name_edit.setText(uname)
                    self.dashboard.shop_account_edit.setText(uname)
                self.dashboard.set_oauth_state(True, username=uname)
            elif chars:
                self.dashboard.set_oauth_state(
                    False,
                    status_message=t("char.pob.ready_count", count=len(chars)),
                    status_color="#6EE7A8",
                )
            elif not background:
                self.dashboard.set_oauth_state(
                    False,
                    status_message=t("char.pob.empty_hint"),
                    status_color="#F3CA63",
                )
            else:
                self.dashboard.set_oauth_state(False)
            self.config.save()
            self._reconfigure_char_sync_timer()
            sel_name = (self.config.selected_char_name or "").strip()
            if self.gear_store.is_legacy_unmigrated() and chars:
                active_name = ""
                active_lvl = 0
                if sel_name:
                    sel_key = _norm_gear_char_key(sel_name)
                    matched_ch = next(
                        (
                            c
                            for c in chars
                            if _norm_gear_char_key(getattr(c, "name", "")) == sel_key
                            or _norm_gear_char_key(getattr(c, "id", "")) == sel_key
                        ),
                        None,
                    )
                    if matched_ch is not None:
                        active_name = matched_ch.name
                        active_lvl = int(matched_ch.level or 0)
                    else:
                        active_name = sel_name
                        active_lvl = int(self.config.character_level or 0)
                elif self._synced_character is not None and self._synced_character.name:
                    active_name = self._synced_character.name
                    active_lvl = int(self._synced_character.level or 0)
                elif cur_ch is not None:
                    active_name = cur_ch.name
                    active_lvl = int(cur_ch.level or 0)
                if active_name:
                    self._switch_active_gear_character(
                        active_name,
                        char_level=active_lvl,
                        load_ui=True,
                        show_empty_hint=not (auto_sync_selected and bool(sel_name)),
                    )
            if auto_sync_selected and chars and sel_name:
                self.sync_poe2_character(sel_name, background=background)

        def _err(msg: str) -> None:
            self._char_sync_in_flight = False
            self.dashboard.set_char_sync_busy(False)
            self.dashboard.set_oauth_state(
                self.poe_oauth.is_authenticated,
                username=self.poe_oauth.tokens.username,
                status_message=msg,
                status_color="#F46060",
            )
            self._reconfigure_char_sync_timer()

        self._spawn(_task, _done, _err)

    def _resolve_cached_char_level(self, char_name: str) -> int:
        raw = (char_name or "").strip()
        if raw.lower().startswith("pob:"):
            raw = raw[4:]
        key = _norm_gear_char_key(raw)
        if not key:
            return 0
        for ch in self._cached_char_list:
            if (
                _norm_gear_char_key(getattr(ch, "name", "")) == key
                or _norm_gear_char_key(getattr(ch, "id", "")) == key
            ):
                return int(getattr(ch, "level", 0) or 0)
        return 0

    def _pick_legacy_gear_owner(self, active_char_name: str, active_char_level: int = 0) -> str:
        if not self.gear_store.is_legacy_unmigrated():
            return ""
        max_req = self.gear_store.legacy_max_req_level()
        eff_level = int(active_char_level or 0)
        if eff_level <= 0:
            eff_level = self._resolve_cached_char_level(active_char_name)
        if max_req > 0 and eff_level > 0 and eff_level < max_req:
            chars_by_lvl = sorted(
                self._cached_char_list,
                key=lambda c: int(getattr(c, "level", 0) or 0),
                reverse=True,
            )
            for ch in chars_by_lvl:
                ch_lvl = int(getattr(ch, "level", 0) or 0)
                ch_name = str(getattr(ch, "name", "") or "").strip()
                if ch_name and ch_lvl >= max_req:
                    return ch_name
            for ch in chars_by_lvl:
                ch_lvl = int(getattr(ch, "level", 0) or 0)
                ch_name = str(getattr(ch, "name", "") or "").strip()
                if ch_name and ch_lvl > eff_level:
                    return ch_name
        return active_char_name

    def _switch_active_gear_character(
        self,
        char_name: str,
        *,
        char_level: int = 0,
        synced_gear: dict[str, ParsedItem] | None = None,
        replace_gear: bool = False,
        load_ui: bool = True,
        show_empty_hint: bool = False,
    ) -> dict[str, ParsedItem]:
        clean_name = (char_name or "").strip()
        if not clean_name:
            return self.gear_store.load_all()
        prev_active = self.gear_store.active_character()
        legacy_owner = self._pick_legacy_gear_owner(clean_name, char_level)
        new_active = self.gear_store.set_active_character(clean_name, legacy_owner=legacy_owner)
        if replace_gear:
            self.gear_store.replace_all(synced_gear or {})
        elif synced_gear:
            self.gear_store.replace_all(synced_gear)
        current_gear = self.gear_store.load_all()
        if load_ui:
            switched_char = bool(prev_active and new_active != prev_active)
            if switched_char and hasattr(self.dashboard, "clear_upgrade_results"):
                self.dashboard.clear_upgrade_results()
            self._load_equipped_gear_into_ui(selected_slot=self.dashboard._selected_gear_slot)
            if not current_gear and show_empty_hint:
                self.dashboard.set_upgrade_status(
                    t("app.upg.char_empty_gear", name=clean_name),
                    kind="info",
                )
            elif current_gear and switched_char:
                self.dashboard.set_upgrade_status(
                    t("dash.upg.status_default"),
                    kind="warning",
                    is_default=True,
                )
        return current_gear

    def sync_poe2_character(self, char_name: str = "", *, background: bool = False) -> None:
        if self._shutting_down or self._char_sync_in_flight:
            return
        if not background and hasattr(self, "dashboard"):
            self.dashboard.sync_char_inputs_to_config()
        target = (char_name or self.config.selected_char_name or "").strip()
        if not target:
            self.refresh_poe2_character_list(auto_sync_selected=True, background=background)
            return
        acct = (self.config.account_name or "").strip()
        local_dir = str(getattr(self.config, "local_builds_dir", "") or "").strip()
        fallback_league = self.config.league or "Standard"
        self._char_sync_in_flight = True
        if not background:
            self.dashboard.set_char_sync_busy(True)

        def _task() -> tuple[SyncedCharacter, BuildProfile | None]:
            client_char = self._resolve_live_client_character()
            return self.poe_oauth.sync_character_auto(
                target,
                account_name=acct,
                local_builds_dir=local_dir,
                force_refresh=not background,
                client_log_char=client_char,
                fallback_league=fallback_league,
                background=background,
            )

        def _done(result: tuple[SyncedCharacter, BuildProfile | None]) -> None:
            self._char_sync_in_flight = False
            self.dashboard.set_char_sync_busy(False)
            synced, pob_profile = result
            should_replace = (
                self.poe_oauth.is_authenticated
                or target.lower().startswith("pob:")
                or self.poe_oauth.store.get_pob_character(target) is not None
            )
            self._apply_synced_character(
                synced,
                pob_profile=pob_profile,
                identifier=target,
                replace_gear=should_replace,
            )

        def _err(msg: str) -> None:
            self._char_sync_in_flight = False
            self.dashboard.set_char_sync_busy(False)
            self.dashboard.set_oauth_state(
                self.poe_oauth.is_authenticated,
                username=self.poe_oauth.tokens.username,
                status_message=msg,
                status_color="#F46060",
            )
            self._reconfigure_char_sync_timer()

        self._spawn(_task, _done, _err)

    def _apply_synced_character(
        self,
        synced: SyncedCharacter,
        pob_profile: BuildProfile | None = None,
        *,
        identifier: str = "",
        replace_gear: bool = False,
    ) -> None:
        self._synced_character = synced
        ident = (identifier or "").strip()
        self.config.selected_char_name = (
            ident if ident.startswith(("pob:", "local:", "ninja:", "client:")) else synced.name
        )
        if synced.level > 0:
            self.config.character_level = max(0, min(100, int(synced.level)))
            self.dashboard.char_level_spin.blockSignals(True)
            self.dashboard.char_level_spin.setValue(self.config.character_level)
            self.dashboard.char_level_spin.blockSignals(False)
            self.dashboard.upg_max_lvl_spin.blockSignals(True)
            self.dashboard.upg_max_lvl_spin.setValue(self.config.character_level)
            self.dashboard.upg_max_lvl_spin.blockSignals(False)
        if synced.account_name and not self.config.account_name.strip():
            self.config.account_name = synced.account_name
            self.dashboard.account_name_edit.setText(synced.account_name)
            self.dashboard.shop_account_edit.setText(synced.account_name)
        self.config.save()

        # 1) Switch per-character equipped gear bucket (Weapon Sets 1..3, Armour, 3 Rings, Flasks, 6 Charms)
        active_gear = self._switch_active_gear_character(
            synced.name,
            char_level=synced.level,
            synced_gear=synced.equipped_by_slot if replace_gear else (synced.equipped_by_slot or None),
            replace_gear=replace_gear,
            load_ui=True,
            show_empty_hint=not bool(synced.equipped_by_slot),
        )

        # 2) Apply exact PoB2/merged BuildProfile when available, else recompute from gear & skills
        if pob_profile is not None:
            if not synced.equipped_by_slot and active_gear and not replace_gear:
                self._build_profile = aggregate_equipped_profile(active_gear, base=pob_profile)
            else:
                self._build_profile = pob_profile
        elif not synced.equipped_by_slot and active_gear and not replace_gear:
            self._build_profile = replace(synced, equipped_by_slot=active_gear).to_build_profile(
                base=self._build_profile
            )
        else:
            self._build_profile = synced.to_build_profile(base=self._build_profile)
        if self._build_profile.preset_key and self._build_profile.preset_key != self.config.active_build_preset:
            self.config.active_build_preset = self._build_profile.preset_key
            self.config.save()
        save_build_profile(self._build_profile)
        self.dashboard.build_tab.set_profile(self._build_profile, emit_signal=False)
        self.overlay.set_build_profile(self._build_profile)
        self.dashboard.set_craft_build_profile(self._build_profile)
        self.dashboard.set_endgame_build_profile(self._build_profile)
        self.dashboard.filter_tab.set_preset_key(self._build_profile.preset_key)

        # 3) Push character metadata (passives, skills, jewels, anoint, ascendancy) to UI & Mini Bar
        self.dashboard.set_synced_character(synced)
        gear_count = len(synced.equipped_by_slot)
        passive_count = len(synced.allocated_passive_set())
        skill_count = len(synced.skills)
        if gear_count == 0 and passive_count == 0 and skill_count > 0:
            status_msg = t(
                "char.sync.done_status_skills",
                name=synced.name,
                level=synced.level,
                skills=skill_count,
            )
        elif ident.startswith("client:") and gear_count == 0 and skill_count == 0:
            status_msg = t(
                "char.sync.live_client_level",
                name=synced.name,
                level=synced.level,
            )
        else:
            status_msg = t(
                "char.sync.done_status",
                name=synced.name,
                level=synced.level,
                gear=gear_count,
                passives=passive_count,
            )
        self.dashboard.set_oauth_state(
            self.poe_oauth.is_authenticated,
            username=self.poe_oauth.tokens.username or synced.account_name,
            status_message=status_msg,
            status_color="#6EE7A8",
        )
        self._update_dock_character_badge()
        self._push_session_ui()

        if self._current_craft_item is not None and self.dashboard.current_craft_direction_mode() == "build":
            self._recompute_craft_plan(self._current_craft_item, *self.dashboard.current_craft_options())

    # --- 1-Click PoB2 Code / Share-Link Import & Management ---

    def _on_header_pob_paste_clicked(self) -> None:
        if self._shutting_down or self._char_sync_in_flight:
            return
        clip_txt = (self.app.clipboard().text() or "").strip()
        if looks_like_pob2_clipboard(clip_txt):
            self.import_pob2_character_async(clip_txt, source_ui="header")
            return
        self._open_pob_import_dialog()

    def _open_pob_import_dialog(self) -> None:
        if self._pob_dialog is not None and self._pob_dialog.isVisible():
            self._pob_dialog.set_saved_pob_characters(
                self._cached_char_list,
                selected_identifier=self.config.selected_char_name,
            )
            self._pob_dialog.raise_()
            self._pob_dialog.activateWindow()
            return

        dlg = PoBImportDialog(
            self.dashboard,
            saved_characters=self._cached_char_list,
            selected_identifier=self.config.selected_char_name,
            show_oauth_shortcut=not self.poe_oauth.is_authenticated,
        )
        self._pob_dialog = dlg
        dlg.import_submitted.connect(
            lambda raw: self.import_pob2_character_async(raw, source_ui="dialog", dialog=dlg)
        )
        dlg.open_ninja_requested.connect(self.dashboard._open_poe_ninja_profile)
        dlg.delete_character_requested.connect(self._delete_pob_character)
        dlg.open_oauth_settings_requested.connect(self.dashboard.open_settings_tab)
        dlg.finished.connect(lambda _res: setattr(self, "_pob_dialog", None))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _import_pob_from_build_tab(self, raw_input: str) -> None:
        self.import_pob2_character_async(raw_input, source_ui="build_tab")

    def _prompt_pob_character_name(
        self,
        parent: QWidget | None,
        *,
        default_name: str,
        char_class: str,
        level: int,
    ) -> str:
        return prompt_pob_character_name(
            parent,
            default_name=default_name,
            char_class=char_class,
            level=level,
        )

    def _resolve_pob_target_character_name(
        self,
        parsed: ParsedPoB2Import,
        *,
        parent_widget: QWidget | None = None,
    ) -> str:
        if parsed.has_explicit_name and (parsed.character.name or "").strip():
            return parsed.character.name.strip()

        cur_char = self._synced_character
        if (
            cur_char is not None
            and (cur_char.name or "").strip()
            and classes_match_for_pob_character(cur_char.char_class, parsed.character)
        ):
            return cur_char.name.strip()

        live_char = self._resolve_live_client_character()
        default_name = ""
        if live_char is not None and (live_char.name or "").strip():
            if not live_char.char_class or classes_match_for_pob_character(
                live_char.char_class, parsed.character
            ):
                default_name = live_char.name.strip()
        if not default_name:
            cls_lbl = (parsed.character.char_class or "PoB2").strip()
            default_name = f"{cls_lbl} Lv{max(1, int(parsed.character.level or 1))}"

        return self._prompt_pob_character_name(
            parent_widget or self.dashboard,
            default_name=default_name,
            char_class=parsed.character.char_class,
            level=parsed.character.level,
        )

    def import_pob2_character_async(
        self,
        raw_input: str,
        *,
        source_ui: str = "header",
        dialog: PoBImportDialog | None = None,
    ) -> None:
        if self._shutting_down or self._char_sync_in_flight:
            return
        clean = (raw_input or "").strip()
        if not clean:
            return
        self.dashboard.sync_char_inputs_to_config()
        acct = (self.config.account_name or "").strip()
        fallback_league = (self.config.league or "Standard").strip() or "Standard"

        self._char_sync_in_flight = True
        self.dashboard.set_char_sync_busy(True)
        if dialog is not None:
            dialog.set_busy(True)
            dialog.set_status(t("char.pob.loading"), ok=None)

        def _task() -> ParsedPoB2Import:
            return self.poe_oauth.parse_pob_import(
                clean,
                fallback_league=fallback_league,
                account_name=acct,
            )

        def _done(parsed: ParsedPoB2Import) -> None:
            self._char_sync_in_flight = False
            self.dashboard.set_char_sync_busy(False)
            if dialog is not None:
                dialog.set_busy(False)

            target_name = self._resolve_pob_target_character_name(
                parsed,
                parent_widget=dialog if (dialog is not None and dialog.isVisible()) else self.dashboard,
            )
            if not target_name:
                if dialog is not None:
                    dialog.set_status("", ok=None)
                return

            client_char = self._resolve_live_client_character()
            if client_char is not None:
                self.poe_oauth._last_client_char = client_char
            synced, prof = self.poe_oauth.save_imported_pob_character(
                parsed,
                character_name=target_name,
                fallback_league=fallback_league,
                account_name=acct,
            )
            chars = self.poe_oauth.list_characters_auto(
                client_log_char=client_char,
                fallback_league=fallback_league,
            )
            self._cached_char_list = list(chars)
            pob_ident = f"pob:{synced.name}"
            if (
                self.config.selected_char_league
                and (synced.league or "") != self.config.selected_char_league
            ):
                self.config.selected_char_league = ""
            self.dashboard.set_character_list(
                chars,
                selected_league=self.config.selected_char_league,
                selected_name=pob_ident,
            )
            self._apply_synced_character(
                synced,
                pob_profile=prof,
                identifier=pob_ident,
                replace_gear=True,
            )

            feedback = t(
                "char.pob.imported_ok",
                name=synced.name,
                level=synced.level,
                gear=len(synced.equipped_by_slot),
                passives=len(synced.allocated_passive_set()),
            )
            self.dashboard.set_upgrade_status(feedback, kind="info")
            if source_ui == "build_tab":
                self.dashboard.build_tab.show_import_feedback(feedback, ok=True)
            if dialog is not None:
                dialog.set_status(feedback, ok=True)
                dialog.accept()

        def _err(msg: str) -> None:
            self._char_sync_in_flight = False
            self.dashboard.set_char_sync_busy(False)
            if dialog is not None:
                dialog.set_busy(False)
                dialog.set_status(msg, ok=False)
            if source_ui == "build_tab":
                self.dashboard.build_tab.show_import_feedback(msg, ok=False)
            self.dashboard.set_upgrade_status(msg, kind="error")
            self.dashboard.set_oauth_state(
                self.poe_oauth.is_authenticated,
                username=self.poe_oauth.tokens.username,
                status_message=msg,
                status_color="#F46060",
            )

        self._spawn(_task, _done, _err)

    def _delete_pob_character(self, name_or_id: str) -> None:
        raw = (name_or_id or "").strip()
        if not raw:
            return
        clean_name = raw[4:].strip() if raw.lower().startswith("pob:") else raw
        removed = self.poe_oauth.delete_pob_character(raw)
        if not removed:
            return
        self.gear_store.delete_character(clean_name)

        client_char = self._resolve_live_client_character()
        fallback_league = (self.config.league or "Standard").strip() or "Standard"
        chars = self.poe_oauth.list_characters_auto(
            client_log_char=client_char,
            fallback_league=fallback_league,
        )
        self._cached_char_list = list(chars)

        if chars:
            next_ch = chars[0]
            next_ident = (
                next_ch.id
                if next_ch.id.startswith(("pob:", "local:", "ninja:", "client:"))
                else next_ch.name
            )
            self.config.selected_char_name = next_ident
            self.config.save()
            self.dashboard.set_character_list(
                chars,
                selected_league=self.config.selected_char_league,
                selected_name=next_ident,
            )
            if self._pob_dialog is not None and self._pob_dialog.isVisible():
                self._pob_dialog.set_saved_pob_characters(chars, selected_identifier=next_ident)
                self._pob_dialog.set_status(
                    t("char.pob.deleted_ok", name=clean_name),
                    ok=True,
                )
            self.sync_poe2_character(next_ident, background=False)
        else:
            self._synced_character = None
            self.config.selected_char_name = ""
            self.config.save()
            self.dashboard.set_character_list([], selected_league="", selected_name="")
            self.dashboard.set_synced_character(None)
            self._load_equipped_gear_into_ui()
            if hasattr(self.dashboard, "clear_upgrade_results"):
                self.dashboard.clear_upgrade_results()
            del_msg = t("char.pob.deleted_ok", name=clean_name)
            self.dashboard.set_upgrade_status(del_msg, kind="info")
            self.dashboard.set_oauth_state(
                self.poe_oauth.is_authenticated,
                username=self.poe_oauth.tokens.username,
                status_message=del_msg,
                status_color="#9DA7BE",
            )
            self._update_dock_character_badge()
            if self._pob_dialog is not None and self._pob_dialog.isVisible():
                self._pob_dialog.set_saved_pob_characters([], selected_identifier="")
                self._pob_dialog.set_status(del_msg, ok=True)

    def _open_character_passive_tree_viewer(self) -> None:
        ch = self._synced_character
        if ch is None:
            return
        alloc = ch.allocated_passive_set()
        if not alloc:
            return
        dlg = PassiveTreePickerDialog(
            self.dashboard,
            initial_notable_id=ch.anoint_notable_id,
            allocated_ids=alloc,
            weapon_set_ids=ch.weapon_set_node_map(),
            character_title=ch.header_label(),
            viewer_only=True,
        )
        dlg.exec()

    def _on_dashboard_overlay_mode_toggled(self, enabled: bool) -> None:
        self.config.dashboard_overlay_mode = bool(enabled)
        self.dashboard.dash_overlay_chk.blockSignals(True)
        self.dashboard.dash_overlay_chk.setChecked(self.config.dashboard_overlay_mode)
        self.dashboard.dash_overlay_chk.blockSignals(False)
        self.config.save()
        if enabled and self.dashboard.isVisible() and IS_WINDOWS:
            bring_window_to_front(int(self.dashboard.winId()), topmost=True)

    def _on_dashboard_hidden_to_game(self) -> None:
        self._restore_game_focus(fallback_poe2=True)
        self._sync_dock_visibility()
        self._sync_live_vertical_dock_visibility()

    def _toggle_ingame_dock(self, checked: bool) -> None:
        self.config.show_ingame_dock = bool(checked)
        self.dashboard.ingame_dock_chk.blockSignals(True)
        self.dashboard.ingame_dock_chk.setChecked(self.config.show_ingame_dock)
        self.dashboard.ingame_dock_chk.blockSignals(False)
        self.config.save()
        self._sync_dock_visibility()

    def set_live_vertical_dock_enabled(self, enabled: bool, *, save: bool = True) -> None:
        on = bool(enabled)
        self.config.show_live_vertical_dock = on
        if save:
            self.config.save()
        if hasattr(self, "dashboard") and hasattr(self.dashboard, "set_live_vertical_dock_checked"):
            self.dashboard.set_live_vertical_dock_checked(on)
        if hasattr(self, "dock") and hasattr(self.dock, "set_live_vertical_dock_enabled"):
            self.dock.set_live_vertical_dock_enabled(on)
        if hasattr(self, "_act_toggle_live_vdock"):
            self._act_toggle_live_vdock.blockSignals(True)
            self._act_toggle_live_vdock.setChecked(on)
            self._act_toggle_live_vdock.blockSignals(False)
        self._sync_live_vertical_dock_visibility()

    def toggle_live_vertical_dock(self) -> None:
        cur = bool(getattr(self.config, "show_live_vertical_dock", True))
        self.set_live_vertical_dock_enabled(not cur)

    def _save_dock_position(self, x: int, y: int) -> None:
        pos = [int(x), int(y)]
        self._last_dock_pos = pos
        layout = dict(self.config.ui_layout) if isinstance(self.config.ui_layout, dict) else {}
        layout["dock_pos"] = pos
        self.config.ui_layout = layout
        self.config.save()

    def _save_live_vertical_dock_position(self, x: int, y: int) -> None:
        pos = [int(x), int(y)]
        self._last_live_vertical_dock_pos = pos
        layout = dict(self.config.ui_layout) if isinstance(self.config.ui_layout, dict) else {}
        layout["live_vertical_dock_pos"] = pos
        self.config.ui_layout = layout
        self.config.save()

    def _sync_live_vertical_dock_visibility(self) -> None:
        if getattr(self, "_shutting_down", False) or not hasattr(self, "live_vertical_dock"):
            return
        if not bool(getattr(self.config, "show_live_vertical_dock", True)):
            if self.live_vertical_dock.isVisible():
                self.live_vertical_dock.hide()
            return
        if hasattr(self, "dashboard") and self.dashboard.isVisible() and not self.dashboard.isMinimized():
            if self.live_vertical_dock.isVisible():
                self.live_vertical_dock.hide()
            return
        if not self.live_vertical_dock.isVisible():
            self.live_vertical_dock.show()
        if IS_WINDOWS and self.live_vertical_dock.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            set_window_topmost(int(self.live_vertical_dock.winId()), True)

    def _sync_live_vertical_dock_watches(self) -> None:
        if not hasattr(self, "live_vertical_dock") or not hasattr(self, "live_search_win"):
            return
        if hasattr(self.live_search_win, "watches_summary_for_dock"):
            watches_list, active_cnt, total_cnt = self.live_search_win.watches_summary_for_dock()
            self.live_vertical_dock.set_watches_summary(
                watches_list,
                active_count=active_cnt,
                total_count=total_cnt,
            )

    def _open_live_window_from_vertical_dock(self) -> None:
        self._acknowledge_all_live_alerts()
        self._open_live_market_studio()

    def _open_watch_from_vertical_dock(self, watch_id: str) -> None:
        self._acknowledge_all_live_alerts()
        self._present_live_search_window()
        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "focus_watch"):
            self.live_search_win.focus_watch(watch_id)

    def _on_vertical_dock_hideout_requested(self, listing: TradeListing) -> None:
        if listing is None:
            return
        stop_live_drop_alert()
        if hasattr(self, "live_vertical_dock"):
            if listing.listing_id:
                self.live_vertical_dock.update_drop_state(listing.listing_id, "sending")
            self.live_vertical_dock.acknowledge_unread()
        self._travel_to_hideout(listing, source="live_vertical_dock")
        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "mark_all_read"):
            self.live_search_win.mark_all_read()

    def _on_vertical_dock_sound_toggled(self, enabled: bool) -> None:
        if hasattr(self, "live_search_win"):
            if hasattr(self.live_search_win, "set_sound_enabled"):
                self.live_search_win.set_sound_enabled(bool(enabled), emit_signal=False)
            elif hasattr(self.live_search_win, "sound_btn"):
                self.live_search_win.sound_btn.blockSignals(True)
                self.live_search_win.sound_btn.setChecked(bool(enabled))
                self.live_search_win.sound_btn.blockSignals(False)

    def _on_live_sound_state_changed(self, enabled: bool) -> None:
        if hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.set_sound_enabled(bool(enabled))

    def _on_live_drop_received(
        self,
        listing: object,
        watch_label: str,
        watch_id: str,
        live_url: str,
    ) -> None:
        if isinstance(listing, TradeListing) and hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.push_drop(
                listing,
                watch_label=watch_label,
                watch_id=watch_id,
                live_url=live_url,
                mark_unread=True,
            )

    def _on_live_listing_passive_marked(self, listing_id: str, reason: str) -> None:
        if hasattr(self, "live_vertical_dock") and listing_id:
            st = "expired" if reason == "expired" else "sold"
            self.live_vertical_dock.update_drop_state(listing_id, st)

    def _on_live_unread_cleared(self) -> None:
        if hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.acknowledge_unread()
        if hasattr(self, "dock") and hasattr(self.dock, "stop_live_alert_flash"):
            self.dock.stop_live_alert_flash()
        if hasattr(self, "dashboard") and hasattr(self.dashboard, "stop_live_alert_flash"):
            self.dashboard.stop_live_alert_flash()

    def _acknowledge_all_live_alerts(self) -> None:
        stop_live_drop_alert()
        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "mark_all_read"):
            self.live_search_win.mark_all_read()
        if hasattr(self, "dock") and hasattr(self.dock, "stop_live_alert_flash"):
            self.dock.stop_live_alert_flash()
        if hasattr(self, "dashboard") and hasattr(self.dashboard, "stop_live_alert_flash"):
            self.dashboard.stop_live_alert_flash()
        if hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.acknowledge_unread()

    def _minimize_live_search_to_vertical_dock(self) -> None:
        if hasattr(self, "live_vertical_dock"):
            self._sync_live_vertical_dock_watches()
        self.set_live_vertical_dock_enabled(True)
        if hasattr(self, "live_vertical_dock") and self.live_vertical_dock.isVisible():
            self.live_vertical_dock.raise_()
            if IS_WINDOWS and self.live_vertical_dock.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
                set_window_topmost(int(self.live_vertical_dock.winId()), True)
        if hasattr(self, "live_search_win"):
            self.live_search_win.hide()

    def _on_live_auth_expired_detected(self, http_status: int, reason: str) -> None:
        if hasattr(self, "trade") and hasattr(self.trade, "mark_poesessid_expired"):
            self.trade.mark_poesessid_expired(reason, http_status=int(http_status or 401))

    def _on_poesessid_periodic_check(self) -> None:
        if getattr(self, "_shutting_down", False):
            return
        if not (self.config.poesessid or "").strip():
            return
        if hasattr(self, "live_search_win") and any(
            bool(getattr(w, "connected", False) and getattr(w, "auth_ok", False))
            for w in getattr(self.live_search_win, "_watches", {}).values()
        ):
            return
        self.verify_poesessid_async(None, force=True, user_initiated=False)

    def verify_poesessid_async(
        self,
        raw_poesessid: str | None = None,
        *,
        force: bool = False,
        user_initiated: bool = False,
    ) -> None:
        """POESESSID geçerliliğini arka planda kontrol eder ve tüm UI yüzeylerini senkronize eder."""
        if getattr(self, "_shutting_down", False):
            return
        sess = (self.config.poesessid if raw_poesessid is None else raw_poesessid or "").strip()
        self._poesessid_check_seq = getattr(self, "_poesessid_check_seq", 0) + 1
        seq = self._poesessid_check_seq
        if not sess:
            missing_res = PoeSessionCheckResult(state="missing", checked_at=time.time())
            self._on_poesessid_check_result(
                missing_res,
                user_initiated=user_initiated,
                checked_sess="",
            )
            return

        if hasattr(self, "dashboard") and hasattr(self.dashboard, "set_poesessid_check_state"):
            self.dashboard.set_poesessid_check_state("checking")
        if hasattr(self, "live_vertical_dock") and sess == (self.config.poesessid or "").strip():
            self.live_vertical_dock.set_poesessid_state("checking")

        def _task() -> PoeSessionCheckResult:
            return self.trade.verify_poesessid(sess, force=force)

        def _done(res: PoeSessionCheckResult) -> None:
            if getattr(self, "_shutting_down", False) or seq != getattr(self, "_poesessid_check_seq", 0):
                return
            self._on_poesessid_check_result(
                res,
                user_initiated=user_initiated,
                checked_sess=sess,
            )

        def _err(msg: str) -> None:
            if getattr(self, "_shutting_down", False) or seq != getattr(self, "_poesessid_check_seq", 0):
                return
            fallback = PoeSessionCheckResult(
                state="network_error",
                checked_at=time.time(),
                detail=msg,
            )
            self._on_poesessid_check_result(
                fallback,
                user_initiated=user_initiated,
                checked_sess=sess,
            )

        self._spawn(_task, _done, _err)

    def _on_poesessid_check_result(
        self,
        result: PoeSessionCheckResult,
        *,
        user_initiated: bool = False,
        checked_sess: str | None = None,
    ) -> None:
        if getattr(self, "_shutting_down", False) or result is None:
            return
        state = (result.state or "unknown").strip().lower()
        acct = (result.account_name or "").strip()
        detail = (result.detail or "").strip()

        saved_sess = (getattr(self.config, "poesessid", "") or "").strip()
        auto_saved = False
        if state == "valid" and checked_sess and checked_sess != saved_sess:
            self.config.poesessid = checked_sess
            self.config.save()
            self.trade.set_poesessid(checked_sess)
            if hasattr(self.trade, "_store_session_result"):
                self.trade._store_session_result(checked_sess, result)
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "set_poesessid"):
                self.live_search_win.set_poesessid(checked_sess)
            if hasattr(self, "dashboard") and hasattr(self.dashboard, "poesessid_edit"):
                if self.dashboard.poesessid_edit.text().strip() != checked_sess:
                    self.dashboard.poesessid_edit.setText(checked_sess)
            saved_sess = checked_sess
            auto_saved = True

        if hasattr(self, "dashboard") and hasattr(self.dashboard, "set_poesessid_check_state"):
            self.dashboard.set_poesessid_check_state(
                state,
                account_name=acct,
                detail=detail,
                auto_saved=bool(auto_saved and user_initiated),
            )

        applies_to_saved = checked_sess is None or checked_sess == saved_sess
        if not applies_to_saved:
            return

        if hasattr(self, "live_vertical_dock"):
            if state in ("valid", "expired", "missing", "checking"):
                self.live_vertical_dock.set_poesessid_state(state, account_name=acct, detail=detail)
            else:
                self.live_vertical_dock.set_poesessid_state("unknown", account_name=acct, detail=detail)

        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "set_poesessid_expired_banner"):
            if state == "expired":
                self.live_search_win.set_poesessid_expired_banner(True, detail=detail)
            elif state in ("valid", "missing"):
                self.live_search_win.set_poesessid_expired_banner(False)

    def _sync_dock_visibility(self) -> None:
        if not self.config.show_ingame_dock:
            if self.dock.isVisible():
                self.dock.hide()
            return

        if self.dashboard.isVisible() and not self.dashboard.isMinimized():
            if self.dock.isVisible():
                self.dock.hide()
            return

        if not IS_WINDOWS:
            return

        fg_hwnd, fg_title = get_foreground_window_info()
        my_hwnds = self._known_overlay_hwnds()
        should_show = False
        if fg_hwnd and fg_hwnd not in my_hwnds and is_poe2_title(fg_title):
            self._game_hwnd_to_restore = fg_hwnd
            should_show = True
        elif fg_hwnd in my_hwnds and find_poe2_hwnd():
            should_show = True

        if should_show:
            if not self.dock.isVisible():
                self.dock.show()
                set_window_topmost(int(self.dock.winId()), True)
        else:
            if self.dock.isVisible():
                self.dock.hide()

    def refresh_economy(self, force: bool = False, include_all: bool = False) -> None:
        def _task():
            leagues = self.economy.get_leagues(force_refresh=force)
            active = self.economy.resolve_league(self.config.league)
            self.economy.ensure_loaded(active, include_all_categories=include_all, force_refresh=force)
            rates = self.economy.get_rates(active)
            quotes = self.economy.search_market(active, "", "ALL", include_all=include_all)
            # Arka planda Trade2 stat listesini de tazelemeyi dene (hata verirse bundled kullanılır)
            self.matcher.refresh_from_trade2_api(self.trade.http)
            return leagues, active, rates, quotes

        def _done(res: tuple) -> None:
            leagues, active, rates, quotes = res
            self._shop_league = active
            self._shop_rates = rates
            if rates and rates.exalted_per_chaos > 0:
                set_display_exalted_per_chaos(rates.exalted_per_chaos)
            if hasattr(self, "live_search_win"):
                self.live_search_win.set_rates(rates)
                self.live_search_win.set_catalog_provider(self.matcher)
            if hasattr(self, "dashboard"):
                self.dashboard.set_stat_catalog_provider(self.matcher)
            self._last_market_quotes = list(quotes)
            self.dashboard.set_leagues(leagues, active)
            self.dashboard.set_rates_header(rates)
            if IS_WINDOWS and self._failed_hotkeys:
                self.dashboard.ticker_lbl.setText(
                    t("app.warn.hotkey_failed", keys=", ".join(self._failed_hotkeys))
                )
            cur_cat = str(self.dashboard.cat_combo.currentData() or "ALL")
            cur_query = self.dashboard.market_search.text().strip()
            cur_all = bool(self.dashboard.all_cats_chk.isChecked())
            if cur_cat != "ALL" or cur_query:
                self._update_dashboard_market(cur_query, cur_cat, cur_all)
            else:
                self.dashboard.set_market_rows(quotes)
            self.dashboard.exchange_tab.update_market_data(rates, quotes)
            self.dashboard.filter_tab.set_market_data(rates, quotes)
            self.dashboard.watcher_tab.set_league(active)
            self._push_session_ui()
            if self._current_craft_item is not None:
                budget, goal = self.dashboard.current_craft_options()
                self._recompute_craft_plan(self._current_craft_item, budget, goal)

        self._spawn(_task, _done, lambda msg: logger.warning("refresh_economy failed: %s", msg))

    def refresh_news(self, force: bool = False) -> None:
        if self._shutting_down or self._news_in_flight or not hasattr(self, "news_client"):
            return
        if not force and not (self.config.show_news_ticker or self.config.maintenance_alerts_enabled):
            return
        self._news_in_flight = True
        lang = self.config.language or "tr"

        def _task() -> NewsFeedSnapshot:
            return self.news_client.fetch_feed(lang=lang, force=force)

        def _done(snap: NewsFeedSnapshot) -> None:
            self._news_in_flight = False
            if self._shutting_down:
                return
            self._last_news_snapshot = snap
            if hasattr(self.dashboard, "set_news_snapshot"):
                self.dashboard.set_news_snapshot(snap)
            self._sync_maintenance_ui()

        def _err(msg: str) -> None:
            self._news_in_flight = False
            logger.debug("refresh_news failed: %s", msg)
            if self._last_news_snapshot is None and hasattr(self.dashboard, "set_news_snapshot"):
                self.dashboard.set_news_snapshot(None)

        self._spawn(_task, _done, _err)

    def _active_effective_notice(self) -> ServerNotice | None:
        if not self.config.maintenance_alerts_enabled:
            return None
        now = time.time()
        candidates: list[ServerNotice] = []
        if self._active_live_notice is not None:
            if self._active_live_notice.expires_at <= 0 or now < self._active_live_notice.expires_at:
                candidates.append(self._active_live_notice)
            else:
                self._active_live_notice = None
        if self._last_news_snapshot is not None and self._last_news_snapshot.active_notice is not None:
            n = self._last_news_snapshot.active_notice
            if n.expires_at <= 0 or now < n.expires_at:
                candidates.append(n)
        for notice in candidates:
            if notice.id and notice.id in self._dismissed_notice_ids:
                continue
            return notice
        return None

    def _sync_maintenance_ui(self) -> None:
        notice = self._active_effective_notice()
        if hasattr(self.dashboard, "set_server_notice"):
            self.dashboard.set_server_notice(notice)
        if hasattr(self.dock, "set_maintenance_notice"):
            if notice is not None:
                msg = notice.message.strip() or (
                    t("news.maint.api_503") if notice.source == "api_503" else ""
                )
                self.dock.set_maintenance_notice(
                    True,
                    msg,
                    minutes=notice.countdown_minutes,
                    url=notice.url,
                )
            else:
                self.dock.set_maintenance_notice(False)

    def _handle_client_log_server_notice(self, ev: Any) -> None:
        txt = str(getattr(ev, "notice_text", "") or "").strip()
        if not txt:
            return
        mins = getattr(ev, "notice_minutes", None)
        now = time.time()
        low = txt.lower()
        if any(tok in low for tok in ("back online", "back up", "maintenance complete", "completed", "tamamlandı")):
            self._active_live_notice = None
            self._sync_maintenance_ui()
            return
        ttl = (int(mins) * 60 + 900) if mins is not None else 3600
        nid = f"client_log:{int(now // 60)}:{txt[:48].lower()}"
        self._active_live_notice = ServerNotice(
            id=nid,
            message=txt,
            severity="urgent",
            source="client_log",
            url="",
            detected_at=now,
            expires_at=now + ttl,
            countdown_minutes=int(mins) if mins is not None else None,
        )
        self._sync_maintenance_ui()

    def _on_maintenance_notice_dismissed(self, notice_id: str) -> None:
        if notice_id:
            self._dismissed_notice_ids.add(notice_id)
        if self._active_live_notice is not None and self._active_live_notice.id == notice_id:
            self._active_live_notice = None
        self._sync_maintenance_ui()

    def _on_dock_maintenance_clicked(self) -> None:
        notice = self._active_effective_notice()
        if notice is not None and notice.url:
            self._open_url(notice.url)
        else:
            self.show_dashboard(tab_index=0)

    def _maybe_flag_api_maintenance(self, err_msg: str, http_status: int = 0) -> None:
        notice = detect_api_maintenance_notice(err_msg, http_status=http_status, now=time.time())
        if notice is None:
            return
        self._active_live_notice = notice
        self._sync_maintenance_ui()

    def _clear_api_503_notice(self) -> None:
        if self._active_live_notice is not None and self._active_live_notice.source == "api_503":
            self._active_live_notice = None
            self._sync_maintenance_ui()

    def _on_live_watch_summary_changed(
        self,
        active_count: int,
        unread_count: int,
        latest_listing: object | None,
    ) -> None:
        self.dock.set_live_status(active_count, unread_count, latest_listing)
        self._sync_live_vertical_dock_watches()
        if hasattr(self.dashboard, "set_live_alert_status"):
            self.dashboard.set_live_alert_status(active_count, unread_count, latest_listing)
        if unread_count <= 0 and self._dash_taskbar_flashing:
            if self.dashboard.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
                flash_window_taskbar(int(self.dashboard.winId()), start=False)
            self._dash_taskbar_flashing = False

    def _on_live_drop_alert_triggered(self, latest_listing: object | None, unread_count: int) -> None:
        live_visible_active = (
            hasattr(self, "live_search_win")
            and self.live_search_win.isVisible()
            and not self.live_search_win.isMinimized()
            and self.live_search_win.isActiveWindow()
        )
        if not live_visible_active:
            if self.dashboard.isVisible() and self.dashboard.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
                flash_window_taskbar(int(self.dashboard.winId()), start=True, count=0, until_focus=True)
                self._dash_taskbar_flashing = True
            now = time.monotonic()
            if (
                hasattr(self, "tray")
                and QSystemTrayIcon.isSystemTrayAvailable()
                and (now - self._last_live_tray_toast_ts) >= 8.0
            ):
                self._last_live_tray_toast_ts = now
                title_txt = str(getattr(latest_listing, "item_name", "") or "").strip() if latest_listing else ""
                if not title_txt and latest_listing is not None:
                    parsed = getattr(latest_listing, "parsed_item", None)
                    title_txt = str(getattr(parsed, "display_title", "") or "").strip()
                msg = (
                    f"{title_txt} ({unread_count})"
                    if title_txt
                    else t("dock.live.tip_unread", count=max(1, int(unread_count)))
                )
                try:
                    self.tray.showMessage(
                        "PoE2 Exalt Overlay — Live",
                        msg,
                        QSystemTrayIcon.MessageIcon.Information,
                        4500,
                    )
                except Exception:
                    pass

    def _update_dashboard_market(self, query: str, category: str, include_all: bool) -> None:
        self._market_filter_seq += 1
        seq = self._market_filter_seq

        def _task():
            active = self.economy.resolve_league(self.config.league)
            return self.economy.search_market(active, query, category, include_all=include_all)

        def _done(rows: list[EconomyQuote]) -> None:
            if seq != self._market_filter_seq:
                return
            self.dashboard.set_market_rows(rows)

        self._spawn(
            _task,
            _done,
            lambda msg: logger.warning("dashboard market update failed: %s", msg),
        )

    def _update_quick_search(self, query: str) -> None:
        def _task():
            active = self.economy.resolve_league(self.config.league)
            return self.economy.search_market(active, query, "ALL", include_all=True)

        self._spawn(
            _task,
            self.overlay.set_quick_results,
            lambda msg: logger.warning("quick search failed: %s", msg),
        )

    def _open_quote_in_overlay(self, quote_obj: EconomyQuote) -> None:
        active = self.economy.resolve_league(self.config.league)
        rates = self.economy.get_rates(active)
        self.overlay.set_economy_quote_preview(quote_obj, rates)
        self.overlay.show_near_cursor(None)

    def _resolve_market_quote_and_payload(
        self,
        raw_query: str,
        selected_quote: EconomyQuote | None,
        instant_only: bool,
    ) -> tuple[str, EconomyQuote | None, dict[str, Any]]:
        active = self.economy.resolve_league(self.config.league)
        quote_obj = selected_quote
        q_clean = (raw_query or "").strip()
        if quote_obj is not None and q_clean:
            q_low = q_clean.lower()
            q_name = (getattr(quote_obj, "name", "") or "").strip().lower()
            q_base = (getattr(quote_obj, "base_type", "") or "").strip().lower()
            q_var = (getattr(quote_obj, "variant", "") or "").strip()
            disp = f"{quote_obj.name} ({quote_obj.base_type})" if quote_obj.base_type and quote_obj.base_type != quote_obj.name else quote_obj.name
            disp_var = f"{disp} [{q_var}]" if q_var else disp
            if q_low not in (q_name, q_base, disp.strip().lower(), disp_var.strip().lower()):
                quote_obj = None
        if quote_obj is None and q_clean:
            hits = self.economy.search_market(active, q_clean, "ALL", include_all=False)
            if not hits:
                hits = self.economy.search_market(active, q_clean, "ALL", include_all=True)
            if hits:
                quote_obj = hits[0]
        payload = self.matcher.build_market_trade_query(
            q_clean,
            quote_obj,
            instant_only=instant_only,
        )
        return active, quote_obj, payload

    def _fetch_market_item_detail(self, quote_obj: EconomyQuote) -> None:
        if quote_obj is None:
            return
        lang = get_language()
        cache_key = ItemDetailsClient.cache_key(quote_obj, lang)

        def _task():
            return self.item_details.fetch_item_details(quote_obj, lang)

        def _done(parsed_item) -> None:
            if hasattr(self.dashboard, "set_market_item_detail_preview"):
                self.dashboard.set_market_item_detail_preview(cache_key, parsed_item)

        def _err(_msg: str) -> None:
            if hasattr(self.dashboard, "set_market_item_detail_preview"):
                self.dashboard.set_market_item_detail_preview(cache_key, None)

        self._spawn(_task, _done, _err)

    def _run_market_live_search(
        self,
        raw_query: str,
        selected_quote: EconomyQuote | None,
        instant_only: bool,
    ) -> None:
        q_clean = (raw_query or "").strip()
        self._market_live_req_seq += 1
        req_seq = self._market_live_req_seq
        extra = (
            self.dashboard.get_market_extra_filters()
            if hasattr(self.dashboard, "get_market_extra_filters")
            else {"stat_filters": [], "corrupt_state": "", "min_sockets": 0}
        )

        def _task():
            active, quote_obj, payload = self._resolve_market_quote_and_payload(
                q_clean, selected_quote, instant_only
            )
            if extra.get("stat_filters") or extra.get("corrupt_state") or extra.get("min_sockets"):
                payload = apply_extra_filters_to_payload(
                    payload,
                    extra.get("stat_filters"),
                    corrupt_state=str(extra.get("corrupt_state") or ""),
                    min_sockets=int(extra.get("min_sockets") or 0),
                )
            rates = self.economy.get_rates(active)
            res = self.trade.search_and_fetch(active, payload, rates, max_listings=12)
            extracted_opts = []
            u_name = ""
            if quote_obj is not None and (quote_obj.category or "").startswith("Unique"):
                u_name = quote_obj.name
            elif payload.get("query", {}).get("name"):
                u_name = str(payload["query"]["name"])
            if u_name and res.listings:
                extracted_opts = extract_unique_stat_options(u_name, res.listings, self.matcher)
            return res, quote_obj, u_name, extracted_opts

        def _done(out: tuple) -> None:
            if req_seq != self._market_live_req_seq:
                return
            res, quote_obj, u_name, extracted_opts = out
            if res.error:
                self._maybe_flag_api_maintenance(res.error)
            else:
                self._clear_api_503_notice()
            self.dashboard.set_market_live_result(
                res,
                matched_quote=quote_obj,
                query_text=q_clean,
            )
            if u_name and extracted_opts and hasattr(self.dashboard, "set_market_unique_stat_options"):
                self.dashboard.set_market_unique_stat_options(
                    extracted_opts,
                    unique_key=u_name.strip().lower(),
                )

        def _err(msg: str) -> None:
            if req_seq != self._market_live_req_seq:
                return
            self._maybe_flag_api_maintenance(msg)
            err_res = TradeSearchResult(
                query_id="",
                total=0,
                trade_url="",
                error=msg,
            )
            self.dashboard.set_market_live_result(err_res, query_text=q_clean)

        self._spawn(_task, _done, _err)

    def _run_market_live_watch(
        self,
        raw_query: str,
        selected_quote: EconomyQuote | None,
        instant_only: bool,
    ) -> None:
        q_clean = (raw_query or "").strip()
        extra = (
            self.dashboard.get_market_extra_filters()
            if hasattr(self.dashboard, "get_market_extra_filters")
            else {"stat_filters": [], "corrupt_state": "", "min_sockets": 0}
        )

        def _task():
            active, quote_obj, payload = self._resolve_market_quote_and_payload(
                q_clean, selected_quote, instant_only
            )
            if extra.get("stat_filters") or extra.get("corrupt_state") or extra.get("min_sockets"):
                payload = apply_extra_filters_to_payload(
                    payload,
                    extra.get("stat_filters"),
                    corrupt_state=str(extra.get("corrupt_state") or ""),
                    min_sockets=int(extra.get("min_sockets") or 0),
                )
            return active, quote_obj, payload

        def _done(out: tuple) -> None:
            active, quote_obj, payload = out
            label = (quote_obj.name if quote_obj is not None else q_clean) or active
            self._open_live_query_url(
                active,
                payload,
                notify_fn=lambda msg, kind: self.dashboard.set_market_action_feedback(msg, kind=kind),
                label=label,
            )

        self._spawn(
            _task,
            _done,
            lambda msg: self.dashboard.set_market_action_feedback(msg, kind="error"),
        )

    def _scan_shop(self, account_name: str) -> None:
        cleaned = account_name.strip()
        if cleaned != self.config.account_name:
            self.config.account_name = cleaned
            self.config.save()

        self.dashboard.set_shop_scan_busy(True, t("app.shop.scanning"))

        def _task() -> ShopScanResult:
            return self.shop_tracker.scan_shop(cleaned)

        def _done(res: ShopScanResult) -> None:
            self._shop_league = res.league
            self._shop_rates = self.economy.get_rates(res.league)
            self._last_shop_audits = list(res.items or [])
            self.dashboard.set_shop_result(res)
            if self.stash_highlight.triage_enabled:
                self._refresh_triage_map()
            sold_events = list(getattr(res, "sold_events", None) or [])
            self._refresh_ledger(sold_events, self._shop_rates)
            if not self._shop_sold_baseline_done:
                self._seen_sold_ids = {ev.listing_id for ev in sold_events if getattr(ev, "listing_id", "")}
                self._shop_sold_baseline_done = True
            else:
                new_sales = [
                    ev for ev in sold_events
                    if getattr(ev, "listing_id", "") and ev.listing_id not in self._seen_sold_ids
                ]
                for ev in new_sales:
                    self._seen_sold_ids.add(ev.listing_id)
                    amt = float(getattr(ev, "listed_exalted", 0.0) or 0.0)
                    if amt > 0:
                        self._session_tracker.add_realized_profit(amt)
                        self._session_last_sale_text = f"+{amt:.0f} Ex"
                if new_sales:
                    self._push_session_ui()

        def _err(msg: str) -> None:
            self.dashboard.set_shop_scan_busy(False)
            self.dashboard.set_shop_status(t("app.shop.scan_err", err=msg), kind="error")

        self._spawn(_task, _done, _err)

    def _audit_single_shop_item(self, audit: ShopItemAudit) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        rates = self._shop_rates or self.economy.get_rates(league)
        acct = self.config.account_name

        def _task() -> ShopItemAudit:
            return self.shop_tracker.audit_item_live(audit, league, rates, account_name=acct)

        def _done(updated: ShopItemAudit) -> None:
            self.dashboard.update_shop_audit_row(updated)
            for idx, existing in enumerate(self._last_shop_audits):
                if existing.listing_id == updated.listing_id:
                    self._last_shop_audits[idx] = updated
                    break
            if self.stash_highlight.triage_enabled:
                self._refresh_triage_map()
            if updated.market_exalted:
                self.dashboard.set_shop_status(
                    t(
                        "app.shop.audit_res",
                        title=updated.item.display_title,
                        price=format_exalted(updated.market_exalted),
                        verdict=updated.verdict_label,
                    ),
                    kind="warning",
                )
            elif updated.note:
                note_low = updated.note.lower()
                is_err = "403" in updated.note or any(
                    tok in note_low for tok in ("429", "hız limiti", "rate limit", "限流")
                )
                self.dashboard.set_shop_status(updated.note, kind="error" if is_err else "warning")

        def _err(msg: str) -> None:
            self.dashboard.set_shop_status(t("app.shop.audit_err", err=msg), kind="error")

        self._spawn(_task, _done, _err)

    def _start_batch_shop_audit(self, audits: list[ShopItemAudit]) -> None:
        if not audits:
            return
        self._batch_cancel.clear()
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        rates = self._shop_rates or self.economy.get_rates(league)
        acct = self.config.account_name

        self.dashboard.set_shop_batch_busy(True, t("app.shop.batch_start"))
        worker = _ShopBatchWorker(
            tracker=self.shop_tracker,
            audits=audits,
            league=league,
            rates=rates,
            account_name=acct,
            cancel_event=self._batch_cancel,
        )
        self._active_workers.add(worker)

        def _on_item(updated: ShopItemAudit) -> None:
            self.dashboard.update_shop_audit_row(updated)

        def _on_prog(msg: str) -> None:
            self.dashboard.set_shop_status(msg, kind="warning")

        def _on_done(msg: str) -> None:
            self._active_workers.discard(worker)
            kind = "error" if "403" in msg else "warning"
            self.dashboard.set_shop_batch_busy(False)
            self.dashboard.set_shop_status(msg, kind=kind)

        worker.signals.item_updated.connect(_on_item)
        worker.signals.progress.connect(_on_prog)
        worker.signals.finished.connect(_on_done)
        QThreadPool.globalInstance().start(worker)

    def _stop_batch_shop_audit(self) -> None:
        self._batch_cancel.set()
        self.dashboard.set_shop_status(t("app.shop.batch_stopping"), kind="warning")

    def _open_shop_item_in_overlay(self, audit: ShopItemAudit) -> None:
        def _task() -> PriceCheckContext:
            return self.pricer.prepare_check_item(audit.item)

        def _done(ctx: PriceCheckContext) -> None:
            self.overlay.set_context(ctx, instant_buyout_default=self.config.instant_buyout_only)
            if audit.market_exalted and audit.market_exalted > 0:
                self.overlay.show_shop_market_hint(audit.market_exalted, sample_size=audit.market_sample_size)
            self.overlay.show_near_cursor(None)

        self._spawn(
            _task,
            _done,
            lambda msg: logger.warning("open shop item in overlay failed: %s", msg),
        )

    def _open_shop_in_browser(self, account_name: str) -> None:
        acct = account_name.strip() or self.config.account_name
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        if acct:
            url = build_trade_site_url(league, build_account_shop_query(acct, status="any"))
        else:
            url = f"https://{get_trade_host()}/trade/search/poe2/{league}"
        self._open_url(url)

    def _load_equipped_gear_into_ui(self, selected_slot: str = "") -> None:
        gear = self.gear_store.load_all()
        ordered = [s for s in SLOT_ORDER if s in gear] + [k for k in gear if k not in SLOT_ORDER]
        target_slot = selected_slot if selected_slot in gear else (ordered[0] if ordered else "")
        self.dashboard.set_equipped_gear(gear, selected_slot=target_slot)
        if target_slot:
            opts = self.dashboard.current_upgrade_options()
            self._select_equipped_gear(target_slot, opts.min_gain_pct, opts.primary_metric)

    def _select_equipped_gear(self, slot: str, min_gain_pct: float, primary_metric: str) -> None:
        gear = self.gear_store.load_all()
        item = gear.get(slot)
        if not item:
            return
        rows = self.upgrade_finder.build_upgrade_filter_rows(
            item,
            min_gain_pct=min_gain_pct,
            primary_metric=primary_metric,
        )
        suggestions = self.matcher.suggest_base_names_for_item(item)
        self.dashboard.set_upgrade_item_context(item, rows, suggested_names=suggestions)

    def _sync_manual_gear_to_pob_store(self) -> None:
        if self.poe_oauth.is_authenticated or self._synced_character is None:
            return
        cname = (self._synced_character.name or "").strip()
        if not cname or self.poe_oauth.store.get_pob_character(cname) is None:
            return
        try:
            self._synced_character.equipped_by_slot = dict(self.gear_store.load())
            self.poe_oauth.store.save_pob_character(self._synced_character, self._build_profile)
            self.poe_oauth.store.save_synced_character(self._synced_character)
        except Exception as exc:
            logger.debug("Failed to sync manual Paperdoll edit to PoB store: %s", exc)

    def _send_overlay_item_to_upgrade(self, item: ParsedItem) -> None:
        slot = self.gear_store.save_item(item)
        self._sync_manual_gear_to_pob_store()
        self._load_equipped_gear_into_ui(selected_slot=slot)
        self.overlay.hide()
        self.dashboard.open_upgrade_tab()
        self.show_dashboard()
        self.dashboard.set_upgrade_status(
            t("app.upg.saved_slot", title=item.display_title, slot=slot_label(slot)),
            kind="warning",
        )

    def _paste_gear_from_clipboard(self) -> None:
        self._paste_gear_to_slot("")

    def _paste_gear_to_slot(self, target_slot: str) -> None:
        txt = self.app.clipboard().text().strip()
        if not is_poe2_item_text(txt):
            self.dashboard.set_upgrade_status(t("app.upg.no_clip"), kind="warning")
            return
        item = parse_item_text(txt)
        pref_set = 1
        if hasattr(self.dashboard, "paperdoll") and hasattr(self.dashboard.paperdoll, "weapon_set"):
            pref_set = self.dashboard.paperdoll.weapon_set()
        slot = self.gear_store.save_item(item, slot=target_slot or None, preferred_weapon_set=pref_set)
        self._sync_manual_gear_to_pob_store()
        self._load_equipped_gear_into_ui(selected_slot=slot)
        self.dashboard.set_upgrade_status(
            t("app.upg.added_slot", title=item.display_title, slot=slot_label(slot)),
            kind="warning",
        )

    def _load_sample_gear(self) -> None:
        sample_item = parse_item_text(SAMPLE_LEVELING_SWORD)
        slot = self.gear_store.save_item(sample_item)
        self._load_equipped_gear_into_ui(selected_slot=slot)
        self.dashboard.set_upgrade_status(t("app.upg.sample_loaded"), kind="warning")

    def _remove_equipped_gear(self, slot: str) -> None:
        self.gear_store.remove_slot(slot)
        self._sync_manual_gear_to_pob_store()
        self._load_equipped_gear_into_ui()

    def _persist_upgrade_prefs(self, options: UpgradeSearchOptions) -> None:
        changed = False
        new_lvl = max(0, min(100, int(options.max_level or 0)))
        if new_lvl != self.config.character_level:
            self.config.character_level = new_lvl
            self.dashboard.char_level_spin.setValue(new_lvl)
            changed = True
        new_budget = max(0.0, float(options.max_budget))
        if new_budget != float(self.config.upgrade_budget):
            self.config.upgrade_budget = new_budget
            changed = True
        if str(options.budget_currency) != str(self.config.upgrade_budget_currency):
            self.config.upgrade_budget_currency = str(options.budget_currency)
            changed = True
        if changed:
            self.config.save()

    def _run_upgrade_search(
        self,
        item: ParsedItem,
        filter_rows: list[TradeFilterRow],
        options: UpgradeSearchOptions,
    ) -> None:
        self._persist_upgrade_prefs(options)
        league_override = self._shop_league
        cached_rates = self._shop_rates
        build_profile = self._build_profile

        def _task() -> UpgradeSearchResult:
            league = league_override or self.economy.resolve_league(self.config.league)
            self.economy.ensure_loaded(league, include_all_categories=False, force_refresh=False)
            rates = cached_rates or self.economy.get_rates(league)
            return self.upgrade_finder.search_upgrades(
                item,
                filter_rows,
                options,
                league=league,
                rates=rates,
                build_profile=build_profile,
            )

        def _done(res: UpgradeSearchResult) -> None:
            if res.league:
                self._shop_league = res.league
            if res.error:
                self._maybe_flag_api_maintenance(res.error)
            else:
                self._clear_api_503_notice()
            self.dashboard.set_upgrade_result(res)

        def _err(msg: str) -> None:
            self._maybe_flag_api_maintenance(msg)
            self.dashboard.set_upgrade_busy(False)
            self.dashboard.set_upgrade_status(t("app.upg.search_err", err=msg), kind="error")

        self._spawn(_task, _done, _err)

    def _open_upgrade_in_browser(
        self,
        item: ParsedItem,
        filter_rows: list[TradeFilterRow],
        options: UpgradeSearchOptions,
    ) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        payload = self.upgrade_finder.build_upgrade_query(item, filter_rows, options)
        self._open_url(build_trade_site_url(league, payload))

    def _run_custom_upgrade_search(
        self,
        item_class: str,
        filter_rows: list[TradeFilterRow],
        options: UpgradeSearchOptions,
    ) -> None:
        self._persist_upgrade_prefs(options)
        league_override = self._shop_league
        cached_rates = self._shop_rates

        def _task() -> UpgradeSearchResult:
            league = league_override or self.economy.resolve_league(self.config.league)
            self.economy.ensure_loaded(league, include_all_categories=False, force_refresh=False)
            rates = cached_rates or self.economy.get_rates(league)
            return self.upgrade_finder.search_custom(item_class, filter_rows, options, league=league, rates=rates)

        def _done(res: UpgradeSearchResult) -> None:
            if res.league:
                self._shop_league = res.league
            if res.error:
                self._maybe_flag_api_maintenance(res.error)
            else:
                self._clear_api_503_notice()
            self.dashboard.set_upgrade_result(res)

        def _err(msg: str) -> None:
            self._maybe_flag_api_maintenance(msg)
            self.dashboard.set_upgrade_busy(False)
            self.dashboard.set_upgrade_status(t("app.upg.search_err", err=msg), kind="error")

        self._spawn(_task, _done, _err)

    def _open_custom_upgrade_in_browser(
        self,
        item_class: str,
        filter_rows: list[TradeFilterRow],
        options: UpgradeSearchOptions,
    ) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        payload = self.upgrade_finder.build_custom_query(item_class, filter_rows, options)
        self._open_url(build_trade_site_url(league, payload))

    def _run_ascendancy_search(self, options: AscendancySearchOptions) -> None:
        league_override = self._shop_league
        cached_rates = self._shop_rates

        def _task() -> AscendancySearchResult:
            league = league_override or self.economy.resolve_league(self.config.league)
            self.economy.ensure_loaded(league, include_all_categories=False, force_refresh=False)
            rates = cached_rates or self.economy.get_rates(league)
            return self.ascendancy_finder.search(options, league=league, rates=rates)

        def _done(res: AscendancySearchResult) -> None:
            if res.league:
                self._shop_league = res.league
            if res.error:
                self._maybe_flag_api_maintenance(res.error)
            else:
                self._clear_api_503_notice()
            self.dashboard.set_ascendancy_result(res)

        def _err(msg: str) -> None:
            self._maybe_flag_api_maintenance(msg)
            self.dashboard.set_ascendancy_busy(False)
            self.dashboard.set_ascendancy_status(t("app.asc.search_err", err=msg), kind="error")

        self._spawn(_task, _done, _err)

    def _present_live_search_window(self) -> None:
        """Anlık Arama penceresini küçültülmüşse geri yükler ve yalnızca Üstte Tut açıksa topmost yapar."""
        if not hasattr(self, "live_search_win"):
            return
        if self.live_search_win.isMinimized():
            self.live_search_win.showNormal()
        else:
            self.live_search_win.show()
        self.live_search_win.raise_()
        self.live_search_win.activateWindow()
        if IS_WINDOWS and self.live_search_win.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            is_pinned = bool(
                hasattr(self.live_search_win, "pin_btn")
                and self.live_search_win.pin_btn.isChecked()
            )
            bring_window_to_front(int(self.live_search_win.winId()), topmost=is_pinned)

    def _persist_live_watches(self) -> None:
        if not hasattr(self, "_live_watches_store") or not hasattr(self, "live_search_win"):
            return
        try:
            self._live_watches_store.save(self.live_search_win.export_saved_watches())
        except Exception as exc:
            logger.debug("Could not persist live search watches: %s", exc)

    def _on_live_watch_start_requested(
        self,
        watch_id: str,
        saved_league: str,
        payload: Any,
        _label: str,
    ) -> None:
        if not isinstance(payload, dict) or not hasattr(self, "live_search_win"):
            return
        clean_payload, _migrated = sanitize_live_query_payload(payload)
        if not isinstance(clean_payload, dict):
            return
        active = self.economy.resolve_league(self.config.league)
        effective_league = active or saved_league

        def _task() -> tuple[str, str, str, int | None, list[str] | None]:
            if hasattr(self.trade, "create_trade_search_with_ids"):
                qid, live_url, err, total, init_ids = self.trade.create_trade_search_with_ids(
                    effective_league, clean_payload, live=True
                )
                return qid, live_url, err, total, (init_ids if qid else None)
            if hasattr(self.trade, "create_trade_search_detailed"):
                qid, live_url, err, total = self.trade.create_trade_search_detailed(
                    effective_league, clean_payload, live=True
                )
                return qid, live_url, err, total, None
            if hasattr(self.trade, "create_trade_search"):
                qid, live_url, err = self.trade.create_trade_search(effective_league, clean_payload, live=True)
                return qid, live_url, err, None, None
            url = to_live_trade_url(build_trade_site_url(effective_league, clean_payload))
            return "", url, "", None, None

        def _done(res: tuple[str, str, str, int | None, list[str] | None]) -> None:
            qid, live_url, err, total, init_ids = res
            if err:
                self._maybe_flag_api_maintenance(err)
            if hasattr(self, "live_search_win"):
                try:
                    self.live_search_win.complete_watch_registration(
                        watch_id,
                        league=effective_league,
                        query_id=qid,
                        live_url=live_url,
                        poesessid=self.config.poesessid,
                        error=err,
                        initial_total=total,
                        initial_result_ids=init_ids,
                    )
                except TypeError:
                    self.live_search_win.complete_watch_registration(
                        watch_id,
                        league=effective_league,
                        query_id=qid,
                        live_url=live_url,
                        poesessid=self.config.poesessid,
                        error=err,
                        initial_total=total,
                    )

        def _err(msg: str) -> None:
            self._maybe_flag_api_maintenance(msg)
            if hasattr(self, "live_search_win"):
                self.live_search_win.fail_watch_registration(watch_id, msg)

        self._spawn(_task, _done, _err)

    def _open_live_market_studio(self) -> None:
        """Piyasa Gezgini'nden veya uyarı butonundan Canlı Market Arama penceresini açar."""
        if not hasattr(self, "live_search_win"):
            return
        active = self.economy.resolve_league(self.config.league)
        self.live_search_win.set_rates(self._shop_rates)
        has_unread = (
            hasattr(self.live_search_win, "total_unread_count")
            and self.live_search_win.total_unread_count() > 0
        )
        has_saved = (
            hasattr(self.live_search_win, "watch_count")
            and self.live_search_win.watch_count() > 0
        )
        if not has_unread and not has_saved:
            self.live_search_win.set_filters_visible(True)
        elif has_saved and not has_unread:
            self.live_search_win.set_filters_visible(False)
        if not self.live_search_win.active_league:
            self.live_search_win._league = active
        self._present_live_search_window()
        if has_unread and hasattr(self.live_search_win, "mark_all_read"):
            self.live_search_win.mark_all_read()

    def _open_live_search_from_dock(self) -> None:
        """Oyun içi Dock canlı takip rozetinden pencereyi açar ve okunmamışları sıfırlar."""
        if not hasattr(self, "live_search_win"):
            return
        self._open_live_market_studio()
        if hasattr(self.live_search_win, "mark_all_read"):
            self.live_search_win.mark_all_read()

    def _quick_hideout_from_dock(self, listing: TradeListing) -> None:
        """Oyun içi Dock hızlı Hideout butonundan tek tıkla satıcıya gider."""
        if listing is None:
            return
        self._travel_to_hideout(listing, source="live_search")
        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "mark_all_read"):
            self.live_search_win.mark_all_read()

    def _start_filtered_live_search(self, payload: dict[str, Any]) -> None:
        """LiveSearchWindow filtre panelinden oluşturulan sorguyu WebSocket'e bağlar."""
        active = self.economy.resolve_league(self.config.league)
        q_obj = (payload or {}).get("query") or {}
        label = str(q_obj.get("name") or q_obj.get("type") or q_obj.get("term") or active)
        self._open_live_query_url(
            active,
            payload,
            notify_fn=lambda msg, kind: self.live_search_win.show_action_feedback(msg, kind=kind)
            if hasattr(self, "live_search_win")
            else None,
            label=label,
            prefill=False,
        )

    def _open_live_query_url(
        self,
        league: str,
        payload: dict[str, Any],
        notify_fn: Callable[[str, str], None] | None = None,
        label: str = "",
        prefill: bool = True,
    ) -> None:
        """Sorguyu uygulama içi gerçek zamanlı WebSocket Anlık Arama penceresinde başlatır."""
        clean_payload, _migrated = sanitize_live_query_payload(payload)
        if isinstance(clean_payload, dict):
            payload = clean_payload
        if notify_fn is not None:
            notify_fn(t("app.live.opening"), "info")

        def _task() -> tuple[str, str, str, int | None, list[str] | None]:
            if hasattr(self.trade, "create_trade_search_with_ids"):
                qid, live_url, err, total, init_ids = self.trade.create_trade_search_with_ids(
                    league, payload, live=True
                )
                return qid, live_url, err, total, (init_ids if qid else None)
            if hasattr(self.trade, "create_trade_search_detailed"):
                qid, live_url, err, total = self.trade.create_trade_search_detailed(
                    league, payload, live=True
                )
                return qid, live_url, err, total, None
            if hasattr(self.trade, "create_trade_search"):
                qid, live_url, err = self.trade.create_trade_search(league, payload, live=True)
                return qid, live_url, err, None, None
            url = to_live_trade_url(build_trade_site_url(league, payload))
            return "", url, "", None, None

        def _done(res: tuple[str, str, str, int | None, list[str] | None]) -> None:
            qid, live_url, err, total, init_ids = res
            if hasattr(self, "live_search_win"):
                self.live_search_win.set_rates(self._shop_rates)
                if prefill:
                    self.live_search_win.prefill_from_payload(payload, label=label)
                if hasattr(self.live_search_win, "add_or_update_watch"):
                    hide_over = bool(
                        not prefill
                        and hasattr(self.live_search_win, "flt_hide_over_chk")
                        and self.live_search_win.flt_hide_over_chk.isChecked()
                    )
                    auto_ho = (
                        bool(self.live_search_win.flt_auto_ho_chk.isChecked())
                        if (not prefill and hasattr(self.live_search_win, "flt_auto_ho_chk"))
                        else None
                    )
                    try:
                        self.live_search_win.add_or_update_watch(
                            league=league,
                            query_id=qid,
                            live_url=live_url,
                            poesessid=self.config.poesessid,
                            label=label,
                            query_payload=payload,
                            hide_above_cap=hide_over,
                            auto_hideout=auto_ho,
                            initial_total=total,
                            initial_result_ids=init_ids,
                        )
                    except TypeError:
                        self.live_search_win.add_or_update_watch(
                            league=league,
                            query_id=qid,
                            live_url=live_url,
                            poesessid=self.config.poesessid,
                            label=label,
                            query_payload=payload,
                            hide_above_cap=hide_over,
                            initial_total=total,
                        )
                else:
                    self.live_search_win.start_session(
                        league=league,
                        query_id=qid,
                        live_url=live_url,
                        poesessid=self.config.poesessid,
                        label=label,
                        query_payload=payload,
                    )
                if err and not qid:
                    self.live_search_win.show_error_banner(err, show_settings=(not self.config.poesessid))
                self._present_live_search_window()
                if notify_fn is not None:
                    notify_fn(t("app.live.started"), "success")
                return
            self._open_url(live_url)

        def _err(_msg: str) -> None:
            self._open_url(to_live_trade_url(build_trade_site_url(league, payload)))

        self._spawn(_task, _done, _err)

    def _open_overlay_live_search(self, url: str) -> None:
        live_url = to_live_trade_url(url)
        if not live_url:
            return
        from urllib.parse import unquote

        m = re.search(r"/trade2?/search/poe2/([^/?#]+)/([^/?#]+)", live_url)
        if m and hasattr(self, "live_search_win"):
            league = unquote(m.group(1))
            query_id = unquote(m.group(2))
            if query_id.startswith("H4sI"):
                decoded = decode_trade_query_slug(query_id)
                if isinstance(decoded, dict):
                    label = str(
                        decoded.get("name")
                        or decoded.get("type")
                        or decoded.get("term")
                        or league
                    ).strip()
                    self._open_live_query_url(
                        league,
                        {"query": decoded, "sort": {"price": "asc"}},
                        label=label,
                    )
                    return
            elif query_id.lower() != "live":
                if hasattr(self.live_search_win, "add_or_update_watch"):
                    self.live_search_win.add_or_update_watch(
                        league=league,
                        query_id=query_id,
                        live_url=live_url,
                        poesessid=self.config.poesessid,
                        label=league,
                    )
                else:
                    self.live_search_win.start_session(
                        league=league,
                        query_id=query_id,
                        live_url=live_url,
                        poesessid=self.config.poesessid,
                        label=league,
                    )
                self._present_live_search_window()
                return
        self._open_url(live_url)

    def _ensure_auto_hideout_state(self) -> tuple[threading.Lock, set[str], deque[str]]:
        lock = getattr(self, "_auto_ho_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._auto_ho_lock = lock
        attempted = getattr(self, "_auto_ho_attempted_ids", None)
        if attempted is None:
            attempted = set()
            self._auto_ho_attempted_ids = attempted
        order = getattr(self, "_auto_ho_attempted_order", None)
        if order is None:
            order = deque()
            self._auto_ho_attempted_order = order
        if not hasattr(self, "_auto_ho_cooldown_until"):
            self._auto_ho_cooldown_until = 0.0
        return lock, attempted, order

    def _record_auto_ho_attempt_locked(self, lid: str) -> None:
        clean = (lid or "").strip()
        if not clean or clean in self._auto_ho_attempted_ids:
            return
        while len(self._auto_ho_attempted_ids) >= _AUTO_HIDEOUT_MAX_ATTEMPTED_IDS:
            if self._auto_ho_attempted_order:
                oldest = self._auto_ho_attempted_order.popleft()
                self._auto_ho_attempted_ids.discard(oldest)
            else:
                self._auto_ho_attempted_ids.pop()
        self._auto_ho_attempted_ids.add(clean)
        self._auto_ho_attempted_order.append(clean)

    def _apply_auto_hideout_result(self, listing: TradeListing, res: TradeActionResult) -> None:
        if listing is None or res is None:
            return
        lid = (getattr(listing, "listing_id", "") or "").strip()
        item_title = (
            listing.item_name
            or (listing.parsed_item.display_title if listing.parsed_item is not None else "")
            or "Item"
        ).strip()
        price_txt = (
            f"{listing.original_amount:g} {listing.original_currency}".strip()
            if listing.original_amount
            else format_exalted(listing.exalted_value)
        )
        seller = (listing.seller or "—").strip()
        status = res.status

        if status in ("success", "copied_whisper"):
            if hasattr(self, "_clear_api_503_notice"):
                self._clear_api_503_notice()
            if status == "copied_whisper" and res.whisper_text:
                app_obj = getattr(self, "app", None) or QApplication.instance()
                if app_obj is not None and hasattr(app_obj, "clipboard"):
                    cb = app_obj.clipboard()
                    if cb is not None:
                        cb.setText(res.whisper_text)
            ok_msg = t("live.auto_ho.sent_ok", item=item_title, price=price_txt, seller=seller)
            if lid and hasattr(self, "live_vertical_dock"):
                self.live_vertical_dock.update_drop_state(lid, "auto_sent", detail=ok_msg)
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "show_action_feedback"):
                self.live_search_win.show_action_feedback(ok_msg, kind="success")
            return

        if status == "in_demand":
            if hasattr(self, "_clear_api_503_notice"):
                self._clear_api_503_notice()
            dem_msg = t("trade.action.in_demand", seller=seller)
            if lid and hasattr(self, "live_vertical_dock"):
                self.live_vertical_dock.update_drop_state(lid, "in_demand", detail=dem_msg)
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "show_action_feedback"):
                self.live_search_win.show_action_feedback(
                    t("live.auto_ho.failed", item=item_title, err=dem_msg),
                    kind="warning",
                )
            return

        friendly = localize_trade_api_error(res.message or "", res.http_status)
        if status == "token_expired" or friendly == t("trade.err.item_unavailable"):
            unavail_msg = (
                friendly if friendly == t("trade.err.item_unavailable") else t("trade.action.token_expired")
            )
            if lid:
                if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "mark_expired"):
                    self.live_search_win.mark_expired([lid])
                if hasattr(self, "live_vertical_dock"):
                    self.live_vertical_dock.update_drop_state(lid, "sold", detail=unavail_msg)
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "show_action_feedback"):
                self.live_search_win.show_action_feedback(
                    t("live.auto_ho.failed", item=item_title, err=unavail_msg),
                    kind="warning",
                )
            return

        if status == "auth_required":
            if res.http_status == 401:
                auth_msg = t("trade.action.auth_invalid")
            elif res.http_status == 403:
                auth_msg = t("trade.action.auth_forbidden")
            else:
                auth_msg = t("trade.action.auth_required")
            if lid and hasattr(self, "live_vertical_dock"):
                self.live_vertical_dock.update_drop_state(
                    lid,
                    "auth_required",
                    detail=res.message or auth_msg,
                )
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "show_action_feedback"):
                self.live_search_win.show_action_feedback(
                    t("live.auto_ho.failed", item=item_title, err=auth_msg),
                    kind="warning",
                )
            return

        if hasattr(self, "_maybe_flag_api_maintenance"):
            self._maybe_flag_api_maintenance(res.message or "", http_status=int(res.http_status or 0))
        if status == "no_token":
            err_txt = t("trade.action.token_missing")
            kind = "warning"
        else:
            err_txt = friendly or res.message or "Unknown"
            kind = "warning" if status == "rate_limited" else "error"
        if lid and hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.update_drop_state(lid, "ready", detail=err_txt)
        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "show_action_feedback"):
            self.live_search_win.show_action_feedback(
                t("live.auto_ho.failed", item=item_title, err=err_txt),
                kind=kind,
            )

    def _on_poll_auto_hideout_requested(self, listing: object, watch_id: str = "") -> None:
        del watch_id
        if not isinstance(listing, TradeListing) or getattr(self, "_shutting_down", False):
            return
        if not (listing.hideout_token or listing.whisper_token):
            return
        if not hasattr(self, "trade") or not hasattr(self.trade, "travel_to_hideout"):
            return
        lid = (listing.listing_id or "").strip()
        lock, attempted_ids, _order = self._ensure_auto_hideout_state()
        with lock:
            if time.monotonic() < self._auto_ho_cooldown_until:
                return
            if lid and lid in attempted_ids:
                return
            if lid:
                self._record_auto_ho_attempt_locked(lid)

        if lid and hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.update_drop_state(lid, "sending")

        def _task() -> TradeActionResult:
            try:
                res = self.trade.travel_to_hideout(listing, auto_confirm_in_demand=True)
            except TypeError:
                res = self.trade.travel_to_hideout(listing)
            if res is not None and res.status in ("success", "copied_whisper"):
                with lock:
                    self._auto_ho_cooldown_until = (
                        time.monotonic() + self._AUTO_HIDEOUT_POST_SUCCESS_COOLDOWN_S
                    )
            return res

        def _done(res: TradeActionResult) -> None:
            if res is not None:
                self._apply_auto_hideout_result(listing, res)

        def _err(err_msg: str) -> None:
            self._apply_auto_hideout_result(
                listing,
                TradeActionResult(status="error", message=err_msg),
            )

        self._spawn(_task, _done, _err)

    def _ensure_live_fetch_state(self) -> tuple[deque[tuple[str, str, list[str], int]], QTimer]:
        q = getattr(self, "_live_fetch_queue", None)
        if q is None:
            q = deque()
            self._live_fetch_queue = q
        if not hasattr(self, "_live_fetch_in_flight"):
            self._live_fetch_in_flight = False
        tmr = getattr(self, "_live_fetch_timer", None)
        if tmr is None:
            tmr = QTimer(self)
            tmr.setSingleShot(True)
            tmr.timeout.connect(self._drain_live_fetch_queue)
            self._live_fetch_timer = tmr
        return q, tmr

    def _fetch_live_search_ids(self, league: str, query_id: str, item_ids: list[str]) -> None:
        clean_ids = [str(x).strip() for x in (item_ids or []) if str(x).strip()]
        if not clean_ids:
            return
        has_detailed = hasattr(self.trade, "fetch_listings_by_ids_detailed")
        has_plain = hasattr(self.trade, "fetch_listings_by_ids")
        if not has_detailed and not has_plain:
            return
        q, tmr = self._ensure_live_fetch_state()
        for existing_lg, existing_qid, existing_ids, _retries in q:
            if existing_lg == league and existing_qid == query_id and existing_ids == clean_ids:
                return
        while len(q) >= 25:
            q.popleft()
        q.append((league, query_id, clean_ids, 0))
        if not self._live_fetch_in_flight and not tmr.isActive():
            self._drain_live_fetch_queue()

    def _drain_live_fetch_queue(self) -> None:
        if getattr(self, "_shutting_down", False):
            return
        q, tmr = self._ensure_live_fetch_state()
        if self._live_fetch_in_flight or not q:
            return
        league, query_id, item_ids, retries = q.popleft()
        has_detailed = hasattr(self.trade, "fetch_listings_by_ids_detailed")
        has_plain = hasattr(self.trade, "fetch_listings_by_ids")
        if not has_detailed and not has_plain:
            return
        self._live_fetch_in_flight = True
        cached_rates = self._shop_rates
        payload = None
        if hasattr(self, "live_search_win"):
            if hasattr(self.live_search_win, "watch_payload"):
                payload = self.live_search_win.watch_payload(query_id)
            if payload is None:
                payload = self.live_search_win.active_query_payload

        def _task() -> tuple:
            limiter = getattr(self.trade, "limiter", None)
            if limiter is not None:
                wait_s = float(limiter.remaining_wait("fetch", background=False))
                if 0.0 < wait_s <= 12.0 and retries < 1:
                    return [], "", wait_s
            rates = cached_rates or self.economy.get_rates(league)
            if has_detailed:
                listings, err = self.trade.fetch_listings_by_ids_detailed(
                    league=league,
                    query_id=query_id,
                    item_ids=item_ids,
                    rates=rates,
                    query_payload=payload,
                    exclude_account=self.config.account_name,
                )
            else:
                listings = self.trade.fetch_listings_by_ids(
                    league=league,
                    query_id=query_id,
                    item_ids=item_ids,
                    rates=rates,
                    query_payload=payload,
                    exclude_account=self.config.account_name,
                )
                err = ""

            auto_cand: TradeListing | None = None
            auto_res: TradeActionResult | None = None
            lsw = getattr(self, "live_search_win", None)
            if (
                listings
                and not err
                and lsw is not None
                and hasattr(lsw, "get_auto_hideout_spec_for_query")
                and hasattr(self.trade, "travel_to_hideout")
            ):
                armed, min_ex, cap_ex, _watch_id = lsw.get_auto_hideout_spec_for_query(query_id)
                if armed:
                    eligible = [
                        cand
                        for cand in listings
                        if bool(cand.hideout_token or cand.whisper_token)
                        and (min_ex <= 0 or cand.exalted_value <= 0 or cand.exalted_value >= min_ex)
                        and (cap_ex <= 0 or cand.exalted_value <= 0 or cand.exalted_value <= cap_ex)
                    ]
                    if eligible:
                        eligible.sort(
                            key=lambda c: (c.exalted_value if c.exalted_value > 0 else float("inf"))
                        )
                        lock, attempted_ids, _order = self._ensure_auto_hideout_state()
                        with lock:
                            if time.monotonic() >= self._auto_ho_cooldown_until:
                                for cand in eligible:
                                    cand_id = (cand.listing_id or "").strip()
                                    if cand_id and cand_id in attempted_ids:
                                        continue
                                    auto_cand = cand
                                    if cand_id:
                                        self._record_auto_ho_attempt_locked(cand_id)
                                    break
                        if auto_cand is not None:
                            try:
                                auto_res = self.trade.travel_to_hideout(
                                    auto_cand,
                                    auto_confirm_in_demand=True,
                                )
                            except TypeError:
                                auto_res = self.trade.travel_to_hideout(auto_cand)
                            except Exception as exc:
                                auto_res = TradeActionResult(status="error", message=str(exc))
                            if auto_res is not None and auto_res.status in ("success", "copied_whisper"):
                                with lock:
                                    self._auto_ho_cooldown_until = (
                                        time.monotonic() + self._AUTO_HIDEOUT_POST_SUCCESS_COOLDOWN_S
                                    )
            return listings, err, 0.0, auto_cand, auto_res

        def _schedule_next() -> None:
            if q and not getattr(self, "_shutting_down", False):
                limiter = getattr(self.trade, "limiter", None)
                rem_ms = (
                    int(float(limiter.remaining_wait("fetch", background=False)) * 1000) + 150
                    if limiter is not None
                    else 0
                )
                delay_ms = min(12_000, max(350, rem_ms))
                tmr.start(delay_ms)

        def _done(out: tuple) -> None:
            listings, err, retry_wait_s = out[:3]
            auto_cand: TradeListing | None = out[3] if len(out) >= 5 else None
            auto_res: TradeActionResult | None = out[4] if len(out) >= 5 else None
            self._live_fetch_in_flight = False
            if retry_wait_s > 0.0 and retries < 1 and not getattr(self, "_shutting_down", False):
                q.appendleft((league, query_id, item_ids, retries + 1))
                tmr.start(max(400, int(retry_wait_s * 1000) + 300))
                return
            if hasattr(self, "live_search_win"):
                if err and hasattr(self.live_search_win, "report_fetch_error"):
                    self.live_search_win.report_fetch_error(query_id, err)
                elif listings:
                    if hasattr(self.live_search_win, "add_listings_for_query"):
                        self.live_search_win.add_listings_for_query(query_id, listings)
                    else:
                        self.live_search_win.add_listings(listings)
            if auto_cand is not None and auto_res is not None:
                self._apply_auto_hideout_result(auto_cand, auto_res)
            _schedule_next()

        def _err(msg: str) -> None:
            self._live_fetch_in_flight = False
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "report_fetch_error"):
                self.live_search_win.report_fetch_error(query_id, msg)
            if q and not getattr(self, "_shutting_down", False):
                tmr.start(400)

        self._spawn(_task, _done, _err)

    def _poll_live_search_watch(
        self,
        league: str,
        query_id: str,
        payload: dict[str, Any],
        force_show: bool,
    ) -> None:
        if not hasattr(self.trade, "poll_newest_listings") or not isinstance(payload, dict):
            return
        cached_rates = self._shop_rates
        known_ids: set[str] | None = None
        if (
            not force_show
            and hasattr(self, "live_search_win")
            and hasattr(self.live_search_win, "known_poll_ids")
        ):
            known_ids = self.live_search_win.known_poll_ids(query_id)

        def _task() -> TradeSearchResult:
            rates = cached_rates or self.economy.get_rates(league)
            try:
                return self.trade.poll_newest_listings(
                    league=league,
                    query_payload=payload,
                    rates=rates,
                    max_listings=10,
                    exclude_account=self.config.account_name,
                    background=not force_show,
                    known_ids=known_ids,
                )
            except TypeError:
                return self.trade.poll_newest_listings(
                    league=league,
                    query_payload=payload,
                    rates=rates,
                    max_listings=10,
                    exclude_account=self.config.account_name,
                    background=not force_show,
                )

        def _done(res: TradeSearchResult) -> None:
            if res.error:
                self._maybe_flag_api_maintenance(res.error)
            else:
                self._clear_api_503_notice()
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "add_polled_listings"):
                self.live_search_win.add_polled_listings(
                    query_id,
                    res.listings,
                    total=res.total,
                    error=res.error or "",
                    force_show=force_show,
                    all_result_ids=res.all_result_ids,
                    fresh_query_id=res.query_id,
                    rate_limit_wait_s=self.trade.limiter.remaining_wait("search", background=False),
                )

        def _err(msg: str) -> None:
            self._maybe_flag_api_maintenance(msg)
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "add_polled_listings"):
                self.live_search_win.add_polled_listings(
                    query_id,
                    [],
                    error=msg,
                    force_show=force_show,
                    rate_limit_wait_s=self.trade.limiter.remaining_wait("search", background=False),
                )

        self._spawn(_task, _done, _err)

    def _verify_live_search_listings(
        self,
        league: str,
        query_id: str,
        listing_ids: list[str],
        manual: bool,
    ) -> None:
        if not listing_ids or not hasattr(self.trade, "check_listings_availability"):
            return
        cached_rates = self._shop_rates
        payload = None
        if hasattr(self, "live_search_win"):
            if hasattr(self.live_search_win, "watch_payload"):
                payload = self.live_search_win.watch_payload(query_id)
            if payload is None:
                payload = self.live_search_win.active_query_payload

        def _task() -> tuple[dict[str, TradeListing], set[str], str]:
            rates = cached_rates or self.economy.get_rates(league)
            return self.trade.check_listings_availability(
                league=league,
                query_id=query_id,
                listing_ids=listing_ids,
                rates=rates,
                query_payload=payload,
                exclude_account=self.config.account_name,
                background=not manual,
            )

        def _done(out: tuple[dict[str, TradeListing], set[str], str]) -> None:
            alive_map, expired_ids, err = out
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "apply_availability_check"):
                self.live_search_win.apply_availability_check(
                    query_id,
                    alive_listings=list(alive_map.values()),
                    expired_ids=expired_ids,
                    error=err,
                    manual=manual,
                    rate_limit_wait_s=self.trade.limiter.remaining_wait("fetch", background=False),
                )

        def _err(msg: str) -> None:
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "apply_availability_check"):
                self.live_search_win.apply_availability_check(
                    query_id,
                    alive_listings=[],
                    expired_ids=set(),
                    error=msg,
                    manual=manual,
                    rate_limit_wait_s=self.trade.limiter.remaining_wait("fetch", background=False),
                )

        self._spawn(_task, _done, _err)

    def _open_settings_from_live_search(self) -> None:
        self.show_dashboard()
        if hasattr(self.dashboard, "focus_poesessid_settings"):
            self.dashboard.focus_poesessid_settings(open_guide=True)
            return
        if hasattr(self.dashboard, "open_settings_tab"):
            self.dashboard.open_settings_tab()
            return
        settings_lbl = t("dash.tab.settings")
        for i in range(self.dashboard.tabs.count()):
            if self.dashboard.tabs.tabText(i) == settings_lbl:
                self.dashboard.tabs.setCurrentIndex(i)
                break

    def _open_upgrade_live_in_browser(
        self,
        item: ParsedItem,
        filter_rows: list[TradeFilterRow],
        options: UpgradeSearchOptions,
    ) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        payload = self.upgrade_finder.build_upgrade_query(item, filter_rows, options)
        self._open_live_query_url(
            league,
            payload,
            lambda msg, kind: self.dashboard.set_upgrade_status(msg, kind=kind),
        )

    def _open_custom_upgrade_live_in_browser(
        self,
        item_class: str,
        filter_rows: list[TradeFilterRow],
        options: UpgradeSearchOptions,
    ) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        payload = self.upgrade_finder.build_custom_query(item_class, filter_rows, options)
        self._open_live_query_url(
            league,
            payload,
            lambda msg, kind: self.dashboard.set_upgrade_status(msg, kind=kind),
        )

    def _open_ascendancy_in_browser(self, options: AscendancySearchOptions) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        payload = build_ascendancy_trade_query(self.matcher, options)
        self._open_url(build_trade_site_url(league, payload))

    def _open_ascendancy_live_in_browser(self, options: AscendancySearchOptions) -> None:
        league = self._shop_league or self.economy.resolve_league(self.config.league)
        payload = build_ascendancy_trade_query(self.matcher, options)
        self._open_live_query_url(
            league,
            payload,
            lambda msg, kind: self.dashboard.set_ascendancy_status(msg, kind=kind),
        )

    def _send_item_to_craft(self, item: ParsedItem) -> None:
        self.overlay.hide()
        self._current_craft_item = item
        self.dashboard.open_craft_tab()
        self.show_dashboard()
        budget, goal = self.dashboard.current_craft_options()
        self._recompute_craft_plan(item, budget, goal)

    def _paste_item_to_craft(self) -> None:
        txt = self.app.clipboard().text().strip()
        if not is_poe2_item_text(txt):
            self.dashboard.set_craft_status(t("app.craft.no_clip"), kind="warning")
            return
        try:
            item = parse_item_text(txt)
        except Exception as exc:
            self.dashboard.set_craft_status(t("app.craft.parse_err", err=exc), kind="error")
            return
        self._send_item_to_craft(item)

    def _load_sample_craft_item(self) -> None:
        item = parse_item_text(SAMPLE_DESECRATED_SWORD)
        self._send_item_to_craft(item)

    def _select_equipped_gear_for_craft(self, slot: str) -> None:
        gear = self.gear_store.load_all()
        item = gear.get(slot)
        if item:
            self._send_item_to_craft(item)

    def _recompute_craft_plan(
        self,
        item: ParsedItem,
        budget_mode: str,
        goal: str,
        force_refresh: bool = False,
    ) -> None:
        self._current_craft_item = item
        league_hint = self._shop_league
        direction_mode = self.dashboard.current_craft_direction_mode()
        build_profile = self._build_profile

        def _task() -> CraftPlanResult:
            league = league_hint or self.economy.resolve_league(self.config.league)
            quotes = None
            rates = self._shop_rates
            try:
                self.economy.ensure_loaded(league, include_all_categories=True, force_refresh=force_refresh)
                quotes = self.economy.get_all_quotes(league, include_all=True)
                rates = self.economy.get_rates(league)
            except Exception:
                pass
            return self.craft_advisor.build_craft_plan(
                item,
                league=league,
                budget_mode=budget_mode,
                goal=goal,
                quotes=quotes if quotes is not None else [],
                rates=rates,
                build_profile=build_profile,
                direction_mode=direction_mode,
            )

        def _done(plan: CraftPlanResult) -> None:
            if plan.league:
                self._shop_league = plan.league
            if plan.rates and plan.rates.exalted_per_divine > 0:
                self._shop_rates = plan.rates
            self.dashboard.set_craft_plan(plan)

        def _err(msg: str) -> None:
            self.dashboard.set_craft_status(t("app.craft.plan_err", err=msg), kind="error")

        self._spawn(_task, _done, _err)

    def _refresh_craft_prices(self) -> None:
        if self._current_craft_item is not None:
            budget, goal = self.dashboard.current_craft_options()
            self._recompute_craft_plan(self._current_craft_item, budget, goal, force_refresh=True)
        else:
            self.refresh_economy(force=True, include_all=True)

    def _hotkey_vk(self, hotkey_id: int) -> int | None:
        hk_map = {
            self.HK_PRICE_CHECK: self.config.hotkey_price_check,
            self.HK_OPEN_TRADE: self.config.hotkey_open_trade,
            self.HK_QUICK_SEARCH: self.config.hotkey_quick_search,
            self.HK_TOGGLE_DASHBOARD: self.config.hotkey_toggle_dashboard,
            self.HK_HIDEOUT: self.config.hotkey_hideout,
        }
        parsed = parse_hotkey(hk_map.get(hotkey_id, ""))
        return parsed[1] if parsed else None

    def _on_hideout_hotkey(self) -> None:
        overlay_hwnds = self._known_overlay_hwnds()
        zone = get_current_zone_status()
        if zone.in_hideout and self.config.hideout_f5_open_world_map:
            sent = send_poe2_key(VK_U, overlay_hwnds=overlay_hwnds)
            if sent:
                msg = (
                    t("app.hideout.in_hideout_last_town", town=zone.last_town)
                    if zone.last_town
                    else t("app.hideout.in_hideout_map")
                )
                if self.dashboard.isVisible():
                    self.dashboard.ticker_lbl.setText(msg)
                if QSystemTrayIcon.isSystemTrayAvailable():
                    self.tray.showMessage("PoE2 Exalt Overlay", msg, QSystemTrayIcon.MessageIcon.Information, 4000)
            return

        clip = self.app.clipboard()
        sent = send_poe2_chat_command(
            "/hideout",
            overlay_hwnds=overlay_hwnds,
            get_clipboard=clip.text,
            set_clipboard=clip.setText,
        )
        if sent and self.dashboard.isVisible():
            self.dashboard.ticker_lbl.setText(t("app.hideout.sent"))

    def _on_win32_hotkey(self, hotkey_id: int) -> None:
        if hotkey_id == self.HK_TOGGLE_DASHBOARD:
            self.toggle_dashboard_overlay()
            return

        if hotkey_id == self.HK_HIDEOUT:
            self._on_hideout_hotkey()
            return

        if hotkey_id == self.HK_QUICK_SEARCH:
            self.overlay.open_quick_search()
            return

        def _notify_copy_failed() -> None:
            msg = t("app.err.copy_item")
            if self.dashboard.isVisible():
                self.dashboard.ticker_lbl.setText(msg)
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray.showMessage("PoE2 Exalt Overlay", msg, QSystemTrayIcon.MessageIcon.Information, 4000)

        overlay_hwnds = self._known_overlay_hwnds()
        trigger_vk = self._hotkey_vk(hotkey_id)
        copied, game_hwnd, cursor = trigger_poe2_copy(overlay_hwnds, trigger_vk=trigger_vk)
        if not copied:
            _notify_copy_failed()
            return
        if game_hwnd:
            self._game_hwnd_to_restore = game_hwnd
        clip_text = self.app.clipboard().text()
        if not is_poe2_item_text(clip_text):
            _notify_copy_failed()
            return

        if hotkey_id == self.HK_OPEN_TRADE:
            def _task():
                return self.pricer.prepare_check(clip_text)

            self._spawn(
                _task,
                lambda ctx: self._open_url(ctx.trade_url),
                lambda msg: logger.warning("open trade url failed: %s", msg),
            )
            return

        if hotkey_id == self.HK_PRICE_CHECK:
            self.check_clipboard_text(clip_text, cursor)

    def _check_current_clipboard(self) -> None:
        txt = self.app.clipboard().text()
        if txt.strip():
            self.check_clipboard_text(txt, None)

    def _bind_context_history_id(self, ctx: PriceCheckContext, entry_id: str) -> None:
        ctx_id = id(ctx)
        self._ctx_history_ids[ctx_id] = entry_id

        def _drop(cid: int = ctx_id, eid: str = entry_id) -> None:
            if self._ctx_history_ids.get(cid) == eid:
                self._ctx_history_ids.pop(cid, None)

        try:
            weakref.finalize(ctx, _drop)
        except TypeError:
            pass

    def _find_history_entry_for_context(self, ctx: PriceCheckContext) -> dict[str, Any] | None:
        entry_id = self._ctx_history_ids.get(id(ctx))
        if entry_id:
            for entry in self.config.history:
                if isinstance(entry, dict) and entry.get("id") == entry_id:
                    return entry
        raw_text = (ctx.item.raw_text or "").strip() if ctx.item is not None else ""
        if raw_text:
            for entry in self.config.history:
                if (
                    isinstance(entry, dict)
                    and str(entry.get("raw_text") or "").strip() == raw_text
                    and (not ctx.league or entry.get("league") == ctx.league)
                ):
                    return entry
        if ctx.trade_url:
            for entry in self.config.history:
                if isinstance(entry, dict) and entry.get("trade_url") == ctx.trade_url:
                    return entry
        return None

    def check_clipboard_text(self, raw_text: str, cursor_pos: tuple[int, int] | None) -> None:
        def _task() -> PriceCheckContext:
            return self.pricer.prepare_check(raw_text)

        def _done(ctx: PriceCheckContext) -> None:
            self.overlay.set_context(ctx, instant_buyout_default=self.config.instant_buyout_only)
            self.overlay.show_near_cursor(cursor_pos)

            price_str = "—"
            if ctx.economy_quote:
                price_str = format_exalted(ctx.economy_quote.exalted_value)
            elif ctx.unidentified_candidates:
                lo = min(c.exalted_value for c in ctx.unidentified_candidates)
                hi = max(c.exalted_value for c in ctx.unidentified_candidates)
                price_str = f"{format_exalted(lo)}–{format_exalted(hi)}"
            else:
                price_str = t("app.price.trade_filter")

            entry_id = uuid.uuid4().hex
            self._bind_context_history_id(ctx, entry_id)
            self.config.add_history({
                "id": entry_id,
                "time": datetime.now().strftime("%H:%M"),
                "title": ctx.item.display_title,
                "rarity": ctx.item.rarity,
                "price": price_str,
                "league": ctx.league,
                "trade_url": ctx.trade_url,
                "raw_text": raw_text,
            })
            self.dashboard.set_history(self.config.history)

        self._spawn(
            _task,
            _done,
            lambda msg: logger.warning("check_clipboard_text failed: %s", msg),
        )

    def _run_trade_search(
        self,
        ctx: PriceCheckContext,
        filter_rows: list[TradeFilterRow],
        use_base: bool,
        match_all: bool,
        instant_only: bool,
    ) -> None:
        def _task() -> TradeSearchResult:
            return self.pricer.run_trade_search(
                ctx,
                filter_rows,
                use_base_type=use_base,
                match_all=match_all,
                instant_only=instant_only,
            )

        def _done(res: TradeSearchResult) -> None:
            if res.error:
                if hasattr(self, "_maybe_flag_api_maintenance"):
                    self._maybe_flag_api_maintenance(res.error)
            else:
                if hasattr(self, "_clear_api_503_notice"):
                    self._clear_api_503_notice()
            self.overlay.set_trade_result(res)
            if res.median_exalted is not None and self.config.history:
                target_entry = self._find_history_entry_for_context(ctx)
                if target_entry is not None:
                    target_entry["price"] = f"~{format_exalted(res.median_exalted)}"
                    self.config.save()
                    self.dashboard.set_history(self.config.history)

        def _err(msg: str) -> None:
            if hasattr(self, "_maybe_flag_api_maintenance"):
                self._maybe_flag_api_maintenance(msg)
            self.overlay.set_trade_result(
                TradeSearchResult(query_id="", total=0, trade_url=ctx.trade_url, error=msg)
            )

        self._spawn(_task, _done, _err)

    def _apply_settings(self, payload: dict[str, Any]) -> None:
        prev_lang = self.config.language
        prev_disp_cur = self.config.display_currency
        prev_sess = (self.config.poesessid or "").strip()
        if "language" in payload:
            self.config.language = set_language(str(payload.get("language", self.config.language)))
        if "trade_host" in payload:
            self.config.trade_host = set_trade_host(str(payload.get("trade_host", self.config.trade_host)))
        if "display_currency" in payload:
            self.config.display_currency = set_display_currency(
                str(payload.get("display_currency", self.config.display_currency))
            )
        self.config.league = str(payload.get("league", "auto"))
        self.config.hotkey_price_check = str(payload.get("hotkey_price_check", "Ctrl+D"))
        self.config.hotkey_open_trade = str(payload.get("hotkey_open_trade", "Ctrl+Alt+D"))
        self.config.hotkey_quick_search = str(payload.get("hotkey_quick_search", "Ctrl+Shift+D"))
        self.config.hotkey_toggle_dashboard = str(
            payload.get("hotkey_toggle_dashboard", self.config.hotkey_toggle_dashboard) or "F9"
        ).strip()
        self.config.hotkey_hideout = str(
            payload.get("hotkey_hideout", self.config.hotkey_hideout) or "F5"
        ).strip()
        self.config.hideout_f5_open_world_map = bool(
            payload.get("hideout_f5_open_world_map", self.config.hideout_f5_open_world_map)
        )
        self.config.overlay_opacity = float(payload.get("overlay_opacity", 0.94))
        self.config.dashboard_overlay_mode = bool(
            payload.get("dashboard_overlay_mode", self.config.dashboard_overlay_mode)
        )
        self.config.dashboard_opacity = max(
            0.55,
            min(1.0, float(payload.get("dashboard_opacity", self.config.dashboard_opacity))),
        )
        self.config.show_ingame_dock = bool(payload.get("show_ingame_dock", self.config.show_ingame_dock))
        if "show_live_vertical_dock" in payload:
            self.config.show_live_vertical_dock = bool(
                payload.get("show_live_vertical_dock", self.config.show_live_vertical_dock)
            )
        if "dock_opacity" in payload:
            self.config.dock_opacity = max(
                0.45, min(1.0, float(payload.get("dock_opacity", self.config.dock_opacity)))
            )
        if "dock_visible_tabs" in payload and isinstance(payload.get("dock_visible_tabs"), (list, tuple)):
            self.config.dock_visible_tabs = [
                str(k).strip()
                for k in payload["dock_visible_tabs"]
                if str(k).strip() in DOCK_TAB_KEYS
            ]
        if "local_builds_dir" in payload:
            self.config.local_builds_dir = str(payload.get("local_builds_dir") or "").strip()
        if "oauth_client_id" in payload:
            self.config.oauth_client_id = str(payload.get("oauth_client_id") or "").strip()
        if "oauth_redirect_uri" in payload:
            self.config.oauth_redirect_uri = (
                str(payload.get("oauth_redirect_uri") or "").strip()
                or "http://127.0.0.1:45678/callback"
            )
        if "char_sync_interval_min" in payload:
            iv_raw = int(payload.get("char_sync_interval_min", 30))
            self.config.char_sync_interval_min = (
                iv_raw if iv_raw in VALID_CHAR_SYNC_INTERVALS else 30
            )
        if "selected_char_league" in payload:
            self.config.selected_char_league = str(payload.get("selected_char_league") or "").strip()
        if "selected_char_name" in payload:
            self.config.selected_char_name = str(payload.get("selected_char_name") or "").strip()
        if "session_hud_enabled" in payload:
            self.config.session_hud_enabled = bool(payload.get("session_hud_enabled", True))
        if "hud_show_character" in payload:
            self.config.hud_show_character = bool(payload.get("hud_show_character", True))
        if "hud_show_chaos" in payload:
            self.config.hud_show_chaos = bool(payload.get("hud_show_chaos", True))
        if "hud_show_zone" in payload:
            self.config.hud_show_zone = bool(payload.get("hud_show_zone", True))
        if "hud_show_deaths" in payload:
            self.config.hud_show_deaths = bool(payload.get("hud_show_deaths", True))
        if "hud_show_build" in payload:
            self.config.hud_show_build = bool(payload.get("hud_show_build", True))
        if "watcher_enabled" in payload:
            self.config.watcher_enabled = bool(payload.get("watcher_enabled", False))
        if "watcher_interval_s" in payload:
            self.config.watcher_interval_s = clamp_poll_interval(payload.get("watcher_interval_s", 60))
        if "client_log_path" in payload:
            self.config.client_log_path = str(payload.get("client_log_path") or "").strip()
        self.config.instant_buyout_only = bool(payload.get("instant_buyout_only", True))
        self.config.min_roll_ratio = float(payload.get("min_roll_ratio", 0.85))
        self.config.character_level = max(0, min(100, int(payload.get("character_level", self.config.character_level))))
        self.config.upgrade_budget = max(0.0, float(payload.get("upgrade_budget", self.config.upgrade_budget)))
        cur = str(payload.get("upgrade_budget_currency", self.config.upgrade_budget_currency))
        self.config.upgrade_budget_currency = cur if cur in ("exalted_eq", "exalted", "divine", "chaos") else "exalted_eq"
        self.config.account_name = str(payload.get("account_name", ""))
        new_sess = str(payload.get("poesessid", "")).strip()
        self.config.poesessid = new_sess
        self.config.show_dashboard_on_start = bool(payload.get("show_dashboard_on_start", True))
        prev_ticker = bool(self.config.show_news_ticker)
        prev_maint = bool(self.config.maintenance_alerts_enabled)
        if "show_news_ticker" in payload:
            self.config.show_news_ticker = bool(payload.get("show_news_ticker", True))
        if "maintenance_alerts_enabled" in payload:
            self.config.maintenance_alerts_enabled = bool(payload.get("maintenance_alerts_enabled", True))
        if "reduced_motion" in payload:
            self.config.reduced_motion = bool(payload.get("reduced_motion", False))
        self.config.auto_check_updates = bool(payload.get("auto_check_updates", self.config.auto_check_updates))
        self.config.auto_check_fork_updates = bool(
            payload.get("auto_check_fork_updates", self.config.auto_check_fork_updates)
        )
        self.config.show_whats_new = bool(payload.get("show_whats_new", self.config.show_whats_new))
        self.config.stash_heatmap_enabled = bool(
            payload.get("stash_heatmap_enabled", self.config.stash_heatmap_enabled)
        )
        self.config.alerts_enabled = bool(payload.get("alerts_enabled", self.config.alerts_enabled))
        self.config.alerts_mid_exalted = max(
            1.0, float(payload.get("alerts_mid_exalted", self.config.alerts_mid_exalted))
        )
        self.config.alerts_high_divines = max(
            0.1, float(payload.get("alerts_high_divines", self.config.alerts_high_divines))
        )
        self.config.chat_macros_enabled = bool(
            payload.get("chat_macros_enabled", self.config.chat_macros_enabled)
        )
        raw_replies = payload.get("quick_replies")
        if isinstance(raw_replies, (list, tuple)):
            self.config.quick_replies = [
                str(r).replace("\r", " ").replace("\n", " ").strip()[:250]
                for r in raw_replies
                if str(r).strip()
            ][:24]
        self.config.save()

        self.poe_oauth.configure(
            client_id=self.config.oauth_client_id,
            redirect_uri=self.config.oauth_redirect_uri,
        )
        self.dashboard.set_oauth_state(
            self.poe_oauth.is_authenticated,
            username=self.poe_oauth.tokens.username,
        )
        self._reconfigure_char_sync_timer()
        if not self.poe_oauth.is_authenticated and self._has_zero_client_id_char_sources():
            self.refresh_poe2_character_list(
                auto_sync_selected=(self._synced_character is None),
                background=True,
            )

        if hasattr(self.dashboard, "news_ticker"):
            self.dashboard.news_ticker.set_ticker_enabled(bool(self.config.show_news_ticker))
            self.dashboard.news_ticker.set_alerts_enabled(bool(self.config.maintenance_alerts_enabled))
        self._apply_reduced_motion_all()
        self._apply_accessible_names_all()
        if hasattr(self, "_news_timer"):
            if self.config.show_news_ticker or self.config.maintenance_alerts_enabled:
                if not self._news_timer.isActive():
                    self._news_timer.start()
                if (not prev_ticker and self.config.show_news_ticker) or (
                    not prev_maint and self.config.maintenance_alerts_enabled
                ):
                    self.refresh_news(force=False)
            else:
                self._news_timer.stop()
        self._sync_maintenance_ui()

        self.dashboard.upg_max_lvl_spin.setValue(self.config.character_level)
        self.dashboard.shop_account_edit.setText(self.config.account_name)
        self.dashboard.set_overlay_mode(
            self.config.dashboard_overlay_mode,
            opacity=self.config.dashboard_opacity,
        )
        if hasattr(self.dashboard, "shop_heatmap_btn"):
            self.dashboard.shop_heatmap_btn.blockSignals(True)
            self.dashboard.shop_heatmap_btn.setChecked(self.config.stash_heatmap_enabled)
            self.dashboard.shop_heatmap_btn.blockSignals(False)
        self.stash_highlight.set_heatmap_enabled(self.config.stash_heatmap_enabled)
        self.overlay.set_alert_settings(
            self.config.alerts_enabled,
            self.config.alerts_mid_exalted,
            self.config.alerts_high_divines,
        )
        self.dock.set_dock_opacity(self.config.dock_opacity)
        self.dock.set_visible_tabs(self.config.dock_visible_tabs)
        self.dock.set_quick_replies(self.config.chat_macros_enabled, self.config.quick_replies)
        self.dock.set_hud_enabled(self.config.session_hud_enabled)
        self.dock.set_hud_chip_options(
            show_char=self.config.hud_show_character,
            show_chaos=self.config.hud_show_chaos,
            show_zone=self.config.hud_show_zone,
            show_deaths=self.config.hud_show_deaths,
            show_build=self.config.hud_show_build,
        )
        if hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.set_dock_opacity(self.config.dock_opacity)
        self._update_dock_character_badge()
        self.dashboard.watcher_tab.set_running(self.config.watcher_enabled)
        self.dashboard.watcher_tab.set_interval(self.config.watcher_interval_s)
        if self.config.watcher_enabled:
            self._watcher_timer.start()
        else:
            self._watcher_timer.stop()
        self._client_log_tailer.set_path(self.config.client_log_path or None, seek_end=True)
        self._push_session_ui()
        if hasattr(self, "_act_ingame_dock"):
            self._act_ingame_dock.blockSignals(True)
            self._act_ingame_dock.setChecked(self.config.show_ingame_dock)
            self._act_ingame_dock.blockSignals(False)
        self.overlay.setWindowOpacity(self.config.overlay_opacity)
        self.trade.set_poesessid(self.config.poesessid)
        if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "set_poesessid"):
            self.live_search_win.set_poesessid(self.config.poesessid)
        if new_sess != prev_sess:
            if hasattr(self.dashboard, "poesessid_expired_banner"):
                self.dashboard.poesessid_expired_banner.hide()
            if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "set_poesessid_expired_banner"):
                self.live_search_win.set_poesessid_expired_banner(False)
            if hasattr(self, "live_vertical_dock"):
                self.live_vertical_dock.set_poesessid_state("checking" if new_sess else "missing")
        if prev_lang != self.config.language:
            idx = self.dashboard.lang_combo.findData(self.config.language)
            if idx >= 0 and self.dashboard.lang_combo.currentIndex() != idx:
                self.dashboard.lang_combo.blockSignals(True)
                self.dashboard.lang_combo.setCurrentIndex(idx)
                self.dashboard.lang_combo.blockSignals(False)
            self.dashboard.retranslate_ui()
            self.overlay.retranslate_ui()
            self.dock.retranslate_ui()
            self.stash_highlight.retranslate_ui()
            self.cheatsheet.retranslate_ui()
            if hasattr(self, "live_search_win"):
                self.live_search_win.retranslate_ui()
            if hasattr(self, "live_vertical_dock"):
                self.live_vertical_dock.retranslate_ui()
            self._retranslate_tray()
            if self.dashboard._selected_gear_slot:
                opts = self.dashboard.current_upgrade_options()
                self._select_equipped_gear(
                    self.dashboard._selected_gear_slot,
                    opts.min_gain_pct,
                    opts.primary_metric,
                )
        if prev_disp_cur != self.config.display_currency:
            self.dashboard.retranslate_ui()
            self.overlay.retranslate_ui()
            self.dock.retranslate_ui()
            if self._shop_rates is not None:
                self.dashboard.set_rates_header(self._shop_rates)
            if self._last_market_quotes:
                self.dashboard.set_market_rows(self._last_market_quotes)
            self.dashboard.set_history(self.config.history)
            self._push_session_ui()
        self._register_hotkeys()
        self._sync_dock_visibility()
        self.set_live_vertical_dock_enabled(self.config.show_live_vertical_dock, save=False)
        if self.config.poesessid:
            self.verify_poesessid_async(self.config.poesessid, force=True, user_initiated=True)
        else:
            self.verify_poesessid_async("", force=True, user_initiated=False)
        self.refresh_economy(force=False, include_all=False)

    def _save_ui_layout(self, layout: dict[str, Any]) -> None:
        prev_layout = self.config.ui_layout if isinstance(self.config.ui_layout, dict) else {}
        prev_dock = prev_layout.get("dock_pos")
        if not (isinstance(prev_dock, (list, tuple)) and len(prev_dock) == 2):
            prev_dock = self._last_dock_pos
        prev_live_v_dock = prev_layout.get("live_vertical_dock_pos")
        if not (isinstance(prev_live_v_dock, (list, tuple)) and len(prev_live_v_dock) == 2):
            prev_live_v_dock = getattr(self, "_last_live_vertical_dock_pos", None)
        prev_overlay = prev_layout.get("overlay")
        if not (isinstance(prev_overlay, dict) and prev_overlay):
            prev_overlay = self._last_overlay_layout

        merged = (
            {k: v for k, v in layout.items() if k != "_scope"}
            if isinstance(layout, dict)
            else {}
        )
        if "dock_pos" in merged and isinstance(merged["dock_pos"], (list, tuple)) and len(merged["dock_pos"]) == 2:
            self._last_dock_pos = [int(merged["dock_pos"][0]), int(merged["dock_pos"][1])]
            merged["dock_pos"] = list(self._last_dock_pos)
        elif isinstance(prev_dock, (list, tuple)) and len(prev_dock) == 2:
            merged["dock_pos"] = [int(prev_dock[0]), int(prev_dock[1])]

        if (
            "live_vertical_dock_pos" in merged
            and isinstance(merged["live_vertical_dock_pos"], (list, tuple))
            and len(merged["live_vertical_dock_pos"]) == 2
        ):
            self._last_live_vertical_dock_pos = [
                int(merged["live_vertical_dock_pos"][0]),
                int(merged["live_vertical_dock_pos"][1]),
            ]
            merged["live_vertical_dock_pos"] = list(self._last_live_vertical_dock_pos)
        elif isinstance(prev_live_v_dock, (list, tuple)) and len(prev_live_v_dock) == 2:
            merged["live_vertical_dock_pos"] = [int(prev_live_v_dock[0]), int(prev_live_v_dock[1])]

        if "overlay" in merged and isinstance(merged["overlay"], dict) and merged["overlay"]:
            self._last_overlay_layout = dict(merged["overlay"])
            merged["overlay"] = dict(self._last_overlay_layout)
        elif isinstance(prev_overlay, dict) and prev_overlay:
            merged["overlay"] = dict(prev_overlay)

        self.config.ui_layout = merged
        self.config.save()

    def _save_overlay_layout(self, overlay_layout: dict[str, Any]) -> None:
        current = dict(self.config.ui_layout) if isinstance(self.config.ui_layout, dict) else {}
        if isinstance(overlay_layout, dict) and overlay_layout:
            self._last_overlay_layout = dict(overlay_layout)
            current["overlay"] = dict(overlay_layout)
        else:
            self._last_overlay_layout = None
            current.pop("overlay", None)
        self.config.ui_layout = current
        self.config.save()

    def _travel_to_hideout(self, listing: TradeListing, source: str = "overlay") -> None:
        if listing is None:
            return
        lid = (getattr(listing, "listing_id", "") or "").strip()
        if lid and hasattr(self, "live_vertical_dock") and source in (
            "live_vertical_dock",
            "live_search",
            "dock",
        ):
            self.live_vertical_dock.update_drop_state(lid, "sending")

        def _update_vdock(state: str, detail: str = "") -> None:
            if lid and hasattr(self, "live_vertical_dock"):
                self.live_vertical_dock.update_drop_state(lid, state, detail=detail)

        def _notify(msg: str, kind: str) -> None:
            if source in ("live_search", "live_vertical_dock") and hasattr(self, "live_search_win"):
                self.live_search_win.show_action_feedback(msg, kind=kind)
            elif source == "ascendancy":
                asc_kind = "ok" if kind == "success" else kind
                self.dashboard.set_ascendancy_status(msg, kind=asc_kind)
            elif source == "market":
                self.dashboard.set_market_action_feedback(msg, kind=kind, listing=listing)
            elif source == "watcher":
                self.dashboard.set_upgrade_action_feedback(msg, kind=kind, listing=listing)
            elif source == "dashboard":
                self.dashboard.set_upgrade_action_feedback(msg, kind=kind, listing=listing)
            elif hasattr(self, "overlay"):
                self.overlay.show_action_feedback(msg, kind=kind, listing=listing)

        def _task() -> TradeActionResult:
            return self.trade.travel_to_hideout(listing)

        def _done(res: TradeActionResult) -> None:
            status = res.status
            if status == "success":
                self._clear_api_503_notice()
                ok_msg = t("trade.action.hideout_ok", seller=listing.seller)
                _update_vdock("sent", ok_msg)
                _notify(ok_msg, "success")
                return
            if status == "in_demand":
                self._clear_api_503_notice()
                dem_msg = t("trade.action.in_demand", seller=listing.seller)
                _update_vdock("in_demand", dem_msg)
                _notify(dem_msg, "warning")
                return
            if status == "copied_whisper":
                if res.whisper_text:
                    self.app.clipboard().setText(res.whisper_text)
                wh_msg = t("trade.action.whisper_copied", seller=listing.seller)
                _update_vdock("sent", wh_msg)
                _notify(wh_msg, "success")
                return
            if status in ("auth_required", "token_expired", "no_token"):
                if status == "token_expired" and lid:
                    if hasattr(self, "live_search_win") and hasattr(self.live_search_win, "mark_expired"):
                        self.live_search_win.mark_expired([lid])
                    _update_vdock("sold", res.message or "")
                elif status in ("auth_required", "no_token"):
                    _update_vdock(
                        "auth_required" if status == "auth_required" else "ready",
                        res.message or "",
                    )
                if status == "token_expired" and localize_trade_api_error(res.message or "", res.http_status) == t("trade.err.item_unavailable"):
                    _notify(t("trade.err.item_unavailable"), "warning")
                    return
                if status == "no_token":
                    key = "trade.action.token_missing"
                elif status == "token_expired":
                    key = "trade.action.token_expired"
                elif res.http_status == 401:
                    key = "trade.action.auth_invalid"
                elif res.http_status == 403:
                    key = "trade.action.auth_forbidden"
                else:
                    key = "trade.action.auth_required"
                _notify(t(key), "warning")
                target_url = res.seller_url or listing.seller_url
                if target_url:
                    self._open_url(target_url)
                return
            self._maybe_flag_api_maintenance(res.message or "", http_status=int(res.http_status or 0))
            friendly = localize_trade_api_error(res.message or "", res.http_status)
            if friendly == t("trade.err.item_unavailable"):
                _update_vdock("sold", friendly)
            else:
                _update_vdock("ready", friendly or res.message or "")
            if friendly:
                _notify(friendly, "error")
            else:
                _notify(t("trade.action.failed", err=res.message or "Unknown"), "error")

        def _err(err_msg: str) -> None:
            self._maybe_flag_api_maintenance(err_msg)
            friendly = localize_trade_api_error(err_msg)
            _update_vdock("ready", friendly or err_msg)
            if friendly:
                _notify(friendly, "error")
            else:
                _notify(t("trade.action.failed", err=err_msg), "error")

        self._spawn(_task, _done, _err)

    def _launch_url(self, url: str) -> bool:
        return launch_external_url(url)

    def _open_url_on_main_thread(self, url: str, hide_overlay_dashboard: bool = True) -> None:
        if not url or self._shutting_down:
            return
        if hide_overlay_dashboard and self.dashboard.isVisible() and self.dashboard.is_overlay_mode():
            self.dashboard.flush_ui_layout()
            self.dashboard.hide()
            self._sync_dock_visibility()
            self._sync_live_vertical_dock_visibility()
        self._launch_url(url)

    def _open_url(self, url: str) -> None:
        if not url:
            return
        if QThread.currentThread() != self.thread():
            self._open_url_requested_sig.emit(url, True)
            return
        self._open_url_on_main_thread(url, hide_overlay_dashboard=True)

    def _restore_game_focus(self, fallback_poe2: bool = False) -> None:
        target = self._game_hwnd_to_restore
        if not target and fallback_poe2 and IS_WINDOWS:
            target = find_poe2_hwnd()
        if target:
            restore_window_focus(target)
            self._game_hwnd_to_restore = 0

    def show_whats_new_dialog(self, updated_from: str = "") -> None:
        if self._shutting_down:
            return
        if self._whats_new_dlg is not None and self._whats_new_dlg.isVisible():
            self._whats_new_dlg.raise_()
            self._whats_new_dlg.activateWindow()
            return
        dlg = WhatsNewDialog(
            current_version=__version__,
            updated_from=updated_from,
            show_on_update=self.config.show_whats_new,
            parent=self.dashboard if self.dashboard.isVisible() else None,
        )
        dlg.check_updates_requested.connect(lambda: self.check_for_updates(manual=True))

        def _on_dismissed(keep_showing: bool) -> None:
            self.config.last_seen_version = __version__
            self.config.show_whats_new = bool(keep_showing)
            self.config.save()
            if hasattr(self.dashboard, "show_whats_new_chk"):
                self.dashboard.show_whats_new_chk.blockSignals(True)
                self.dashboard.show_whats_new_chk.setChecked(self.config.show_whats_new)
                self.dashboard.show_whats_new_chk.blockSignals(False)
            self._whats_new_dlg = None

        dlg.dismissed.connect(_on_dismissed)
        self._whats_new_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def check_for_updates(self, manual: bool = False) -> None:
        if self._shutting_down or self._update_check_in_flight:
            return
        self._update_check_in_flight = True
        if manual:
            self.dashboard.set_update_status(t("dash.set.upd_checking"), color="#F3CA63", busy=True)

        skipped = self.config.skipped_version

        def _task() -> UpdateCheckResult:
            return self.updater.check_for_updates(
                current_version=__version__,
                ignore_skipped=manual,
                skipped_version=skipped,
            )

        def _done(res: UpdateCheckResult) -> None:
            self._update_check_in_flight = False
            if res.status == "up_to_date":
                self.dashboard.set_update_status(
                    t("dash.set.upd_up_to_date", ver=__version__),
                    color="#6EE7A8",
                    busy=False,
                )
            elif res.status == "skipped" and res.info is not None:
                self.dashboard.set_update_status(
                    t("dash.set.upd_skipped", ver=res.info.latest_version),
                    color="#9DA7BE",
                    busy=False,
                )
            elif res.status == "update_available" and res.info is not None:
                self.dashboard.set_update_status(
                    t("dash.set.upd_available", ver=res.info.latest_version),
                    color="#F3CA63",
                    busy=False,
                )
                self._open_update_dialog(res.info)
            else:
                if manual:
                    self.dashboard.set_update_status(
                        t("dash.set.upd_error", err=res.error or "Unknown"),
                        color="#F48B8B",
                        busy=False,
                    )
                else:
                    self.dashboard.set_update_status("", busy=False)

        def _err(msg: str) -> None:
            self._update_check_in_flight = False
            if manual:
                self.dashboard.set_update_status(
                    t("dash.set.upd_error", err=msg),
                    color="#F48B8B",
                    busy=False,
                )
            else:
                self.dashboard.set_update_status("", busy=False)

        self._spawn(_task, _done, _err)

    def _relaunch_as_admin(self) -> None:
        from ..__main__ import _release_single_instance_mutex

        _release_single_instance_mutex()
        if relaunch_as_admin():
            QTimer.singleShot(400, self.app.quit)

    def check_for_fork_updates(self, manual: bool = False) -> None:
        if self._shutting_down or self._fork_update_check_in_flight:
            return
        self._fork_update_check_in_flight = True
        if manual:
            self.dashboard.set_fork_update_status(t("dash.set.upd_checking"), color="#F3CA63", busy=True)

        skipped = self.config.skipped_version

        def _task() -> UpdateCheckResult:
            return self.fork_updater.check_for_updates(
                current_version=__fork_version__,
                ignore_skipped=manual,
                skipped_version=skipped,
            )

        def _done(res: UpdateCheckResult) -> None:
            self._fork_update_check_in_flight = False
            if res.status == "up_to_date":
                self.dashboard.set_fork_update_status(
                    t("dash.set.upd_up_to_date", ver=__fork_version__),
                    color="#6EE7A8",
                    busy=False,
                )
            elif res.status == "skipped" and res.info is not None:
                self.dashboard.set_fork_update_status(
                    t("dash.set.upd_skipped", ver=res.info.latest_version),
                    color="#9DA7BE",
                    busy=False,
                )
            elif res.status == "update_available" and res.info is not None:
                self.dashboard.set_fork_update_status(
                    t("dash.set.upd_available", ver=res.info.latest_version),
                    color="#F3CA63",
                    busy=False,
                )
                self._open_update_dialog(
                    res.info,
                    updater=self.fork_updater,
                    current_ver=__fork_version__,
                )
            else:
                if manual:
                    self.dashboard.set_fork_update_status(
                        t("dash.set.upd_error", err=res.error or "Unknown"),
                        color="#F48B8B",
                        busy=False,
                    )
                else:
                    self.dashboard.set_fork_update_status("", busy=False)

        def _err(msg: str) -> None:
            self._fork_update_check_in_flight = False
            if manual:
                self.dashboard.set_fork_update_status(
                    t("dash.set.upd_error", err=msg),
                    color="#F48B8B",
                    busy=False,
                )
            else:
                self.dashboard.set_fork_update_status("", busy=False)

        self._spawn(_task, _done, _err)

    def _open_update_dialog(
        self,
        info: UpdateInfo,
        *,
        updater: AppUpdater | None = None,
        current_ver: str = __version__,
    ) -> None:
        if self._update_dlg is not None and self._update_dlg.isVisible():
            self._update_dlg.raise_()
            self._update_dlg.activateWindow()
            return
        active_updater = updater or self.updater
        dlg = UpdateAvailableDialog(
            info,
            parent=self.dashboard if self.dashboard.isVisible() else None,
        )
        dlg.install_requested.connect(
            lambda inf: self._start_update_download(inf, dlg, updater=active_updater, current_ver=current_ver)
        )
        dlg.cancel_download_requested.connect(lambda: self._update_cancel.set())
        dlg.skip_version_requested.connect(self._on_skip_update_version)
        dlg.finished.connect(lambda _res: setattr(self, "_update_dlg", None))
        self._update_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_skip_update_version(self, ver: str) -> None:
        self.config.skipped_version = ver.strip().lstrip("vV")
        self.config.save()
        self.dashboard.set_update_status(t("dash.set.upd_skipped", ver=self.config.skipped_version), color="#9DA7BE")
        self.dashboard.set_fork_update_status(t("dash.set.upd_skipped", ver=self.config.skipped_version), color="#9DA7BE")

    def _start_update_download(
        self,
        info: UpdateInfo,
        dlg: UpdateAvailableDialog,
        *,
        updater: AppUpdater | None = None,
        current_ver: str = __version__,
    ) -> None:
        active_updater = updater or self.updater
        self._update_cancel = threading.Event()
        worker = _DownloadWorker(active_updater, info, self._update_cancel)
        self._active_workers.add(worker)

        def _on_prog(done: int, total: int) -> None:
            if dlg is self._update_dlg:
                dlg.set_progress(done, total)

        def _on_done(path_str: str) -> None:
            self._active_workers.discard(worker)
            dl_path = Path(path_str)
            ok, err = active_updater.launch_update_and_prepare_exit(dl_path, info, current_version=current_ver)
            if ok:
                if dlg is self._update_dlg:
                    dlg.set_status_message(t("upd.dlg.launching"), color="#6EE7A8")
                from ..__main__ import _release_single_instance_mutex

                _release_single_instance_mutex()
                QTimer.singleShot(400, self.app.quit)
            else:
                if dlg is self._update_dlg:
                    dlg.set_download_error(t("upd.dlg.non_win_downloaded", path=str(dl_path)) if "Windows only" in err else err)

        def _on_fail(msg: str) -> None:
            self._active_workers.discard(worker)
            if dlg is self._update_dlg:
                if "cancelled" in msg.lower():
                    dlg.set_download_error(t("upd.dlg.cancelled"))
                else:
                    dlg.set_download_error(t("upd.dlg.download_err", err=msg))

        worker.signals.progress.connect(_on_prog)
        worker.signals.finished.connect(_on_done)
        worker.signals.failed.connect(_on_fail)
        QThreadPool.globalInstance().start(worker)

    def _refresh_conquerors_castles(self, force: bool = False) -> None:
        """GGG Conquerors of Wraeclast canlı kale savaşı API verisini arka planda çeker."""
        if self._shutting_down or self._conquerors_in_flight or not hasattr(self, "conquerors"):
            return
        self._conquerors_in_flight = True
        league = self.economy.resolve_league(self.config.league)
        self.dashboard.set_conquerors_loading(True)

        def _task() -> Any:
            return self.conquerors.fetch_castles(league, force=force)

        def _done(snap: Any) -> None:
            self._conquerors_in_flight = False
            if self._shutting_down:
                return
            self.dashboard.set_conquerors_snapshot(snap)

        def _err(msg: str) -> None:
            self._conquerors_in_flight = False
            logger.debug("_refresh_conquerors_castles failed: %s", msg)
            if not self._shutting_down:
                self.dashboard.set_conquerors_loading(False)

        self._spawn(_task, _done, _err)

    def _reload_hot_data_caches(self) -> None:
        """Sıcak veri paketi değiştiğinde bellek içi katalog ve sözlük önbelleklerini tazeler."""
        self.matcher.reload_data_catalogs()
        reset_base_item_class_cache()
        get_icon_resolver().reload_bundled()
        load_craft_pools.cache_clear()
        clear_endgame_cache()
        reset_atlas_tree_map_cache()
        load_client_lang_map.cache_clear()
        self.dashboard.set_item_name_catalog(self.matcher.all_item_names())
        self.dashboard.set_stat_catalog_provider(self.matcher)
        self.dashboard.reload_endgame_data()
        if hasattr(self, "live_search_win"):
            self.live_search_win.set_catalog_provider(self.matcher)
        if hasattr(self, "cheatsheet"):
            self.cheatsheet.retranslate_ui()
        if hasattr(self.dashboard, "paperdoll"):
            self.dashboard.paperdoll.update()

    def check_and_install_data_pack(self) -> None:
        """Reinstall gerekmeden SHA-256 doğrulamalı sıcak veri paketini kontrol edip yükler."""
        if self._shutting_down or self._data_update_in_flight:
            return
        self._data_update_in_flight = True
        self.dashboard.set_data_update_status(t("dash.set.data_upd_checking"), color="#F3CA63", busy=True)

        def _check_task() -> DataUpdateInfo | None:
            return self.data_updater.check_for_data_update(current_app_version=__version__)

        def _on_check_err(msg: str) -> None:
            self._data_update_in_flight = False
            self.dashboard.set_data_update_status(
                t("dash.set.data_upd_error", err=msg),
                color="#F48B8B",
                busy=False,
            )

        def _on_check_done(info: DataUpdateInfo | None) -> None:
            if self._shutting_down:
                self._data_update_in_flight = False
                return
            if info is None:
                self._data_update_in_flight = False
                cur = self.data_updater.local_data_version() or __version__
                self.dashboard.set_data_update_status(
                    t("dash.set.data_upd_latest", ver=cur),
                    color="#6EE7A8",
                    busy=False,
                )
                return

            self.dashboard.set_data_update_status(
                t("dash.set.data_upd_downloading", ver=info.data_version),
                color="#F3CA63",
                busy=True,
            )

            def _install_task() -> tuple[bool, str]:
                return self.data_updater.download_and_install(info)

            def _on_install_done(res: tuple[bool, str]) -> None:
                self._data_update_in_flight = False
                ok, msg = res
                if ok:
                    self._reload_hot_data_caches()
                    self.dashboard.set_data_pack_version(self.data_updater.local_data_version())
                    self.dashboard.set_data_update_status(
                        t("dash.set.data_upd_done", ver=info.data_version, count=info.file_count),
                        color="#6EE7A8",
                        busy=False,
                    )
                else:
                    self.dashboard.set_data_update_status(
                        t("dash.set.data_upd_error", err=msg),
                        color="#F48B8B",
                        busy=False,
                    )

            def _on_install_err(msg: str) -> None:
                self._data_update_in_flight = False
                self.dashboard.set_data_update_status(
                    t("dash.set.data_upd_error", err=msg),
                    color="#F48B8B",
                    busy=False,
                )

            self._spawn(_install_task, _on_install_done, _on_install_err)

        self._spawn(_check_task, _on_check_done, _on_check_err)

    def reset_hot_data_pack(self) -> None:
        """Kurulu sıcak veri paketini temizleyip gömülü varsayılan verilere geri döner."""
        if self._shutting_down or self._data_update_in_flight:
            return
        try:
            self.data_updater.rollback_or_clear()
            self._reload_hot_data_caches()
            self.dashboard.set_data_pack_version("")
            self.dashboard.set_data_update_status(
                t("dash.set.data_upd_reset"),
                color="#9DA7BE",
                busy=False,
            )
        except Exception as exc:
            self.dashboard.set_data_update_status(
                t("dash.set.data_upd_error", err=str(exc)),
                color="#F48B8B",
                busy=False,
            )

    def _cleanup(self) -> None:
        self._shutting_down = True
        self._dock_watch_timer.stop()
        if hasattr(self, "_session_timer"):
            self._session_timer.stop()
        if hasattr(self, "_watcher_timer"):
            self._watcher_timer.stop()
        if hasattr(self, "_char_sync_timer"):
            self._char_sync_timer.stop()
        char_init = getattr(self, "_char_sync_init_timer", None)
        if char_init is not None:
            char_init.stop()
        try:
            self._watcher.save()
        except Exception as exc:
            logger.debug("Could not persist watcher rules: %s", exc)
        try:
            save_snapshot(self._session_tracker.snapshot(), self._session_state_path)
        except Exception as exc:
            logger.debug("Could not persist session snapshot: %s", exc)
        if self._whats_new_timer is not None:
            self._whats_new_timer.stop()
        if self._update_check_timer is not None:
            self._update_check_timer.stop()
        fork_upd_timer = getattr(self, "_fork_update_check_timer", None)
        if fork_upd_timer is not None:
            fork_upd_timer.stop()
        news_init = getattr(self, "_news_init_timer", None)
        if news_init is not None:
            news_init.stop()
        news_timer = getattr(self, "_news_timer", None)
        if news_timer is not None:
            news_timer.stop()
        poe_init = getattr(self, "_poesessid_init_timer", None)
        if poe_init is not None:
            poe_init.stop()
        poe_health = getattr(self, "_poesessid_health_timer", None)
        if poe_health is not None:
            poe_health.stop()
        live_fetch_timer = getattr(self, "_live_fetch_timer", None)
        if live_fetch_timer is not None:
            live_fetch_timer.stop()
        live_fetch_queue = getattr(self, "_live_fetch_queue", None)
        if live_fetch_queue is not None:
            live_fetch_queue.clear()
        stop_live_drop_alert()
        if hasattr(self.dock, "stop_live_alert_flash"):
            self.dock.stop_live_alert_flash()
        if hasattr(self.dashboard, "news_ticker"):
            self.dashboard.news_ticker.stop()
        if hasattr(self.dashboard, "stop_live_alert_flash"):
            self.dashboard.stop_live_alert_flash()
        self.dock.hide()
        if hasattr(self, "live_vertical_dock"):
            self.live_vertical_dock.acknowledge_unread()
            self.live_vertical_dock.hide()
            self.live_vertical_dock.close()
        self.stash_highlight.hide()
        if hasattr(self, "cheatsheet"):
            self.cheatsheet.hide()
        if hasattr(self, "live_search_win"):
            if hasattr(self.live_search_win, "stop_drop_alert_feedback"):
                self.live_search_win.stop_drop_alert_feedback()
            try:
                self._persist_live_watches()
            except Exception as exc:
                logger.debug("Could not persist live search watches on cleanup: %s", exc)
            self.live_search_win.stop_session()
            self.live_search_win.hide()
        self.dashboard.flush_ui_layout()
        self.overlay.flush_ui_layout()
        self._batch_cancel.set()
        self._update_cancel.set()
        if hasattr(self, "poe_oauth") and hasattr(self.poe_oauth, "_cancel_event"):
            self.poe_oauth._cancel_event.set()
        self.hotkey_filter.unregister_all()
        if not QThreadPool.globalInstance().waitForDone(1500):
            logger.warning("Timed out waiting for background workers before closing HTTP clients.")
        for client_name, client in (
            ("economy", self.economy),
            ("trade", self.trade),
            ("updater", self.updater),
            ("fork_updater", getattr(self, "fork_updater", None)),
            ("data_updater", getattr(self, "data_updater", None)),
            ("news_client", getattr(self, "news_client", None)),
            ("conquerors", getattr(self, "conquerors", None)),
            ("poe_oauth", getattr(self, "poe_oauth", None)),
        ):
            if client is None:
                continue
            try:
                client.close()
            except Exception as exc:
                logger.warning("Error closing %s client: %s", client_name, exc)

    def _apply_reduced_motion_all(self) -> None:
        rm = bool(getattr(self.config, "reduced_motion", False))
        for target in (
            getattr(self, "dashboard", None),
            getattr(self, "dock", None),
            getattr(self, "live_vertical_dock", None),
            getattr(self, "live_search_win", None),
            getattr(self, "stash_highlight", None),
            getattr(self, "overlay", None),
        ):
            if target is not None and hasattr(target, "set_reduced_motion"):
                try:
                    target.set_reduced_motion(rm)
                except Exception:
                    pass

    def _apply_accessible_names_all(self) -> None:
        from .theme import apply_accessible_names

        for target in (
            getattr(self, "dashboard", None),
            getattr(self, "dock", None),
            getattr(self, "live_vertical_dock", None),
            getattr(self, "live_search_win", None),
            getattr(self, "overlay", None),
        ):
            if target is not None:
                try:
                    apply_accessible_names(target)
                except Exception:
                    pass

