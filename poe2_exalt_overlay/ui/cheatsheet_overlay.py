"""Path of Exile 2 Patch 1.0 hızlı kılavuz ve terimler sözlüğü (Cheat Sheet & Glossary) penceresi."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import get_language, normalize_language, t
from .theme import create_exalt_icon

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "cheatsheets.json"

SECTION_KEYS: tuple[str, ...] = ("acts", "bosses", "crafting", "glossary")

_TAB_LOCALE_KEYS: dict[str, str] = {
    "acts": "cs.tab.acts",
    "bosses": "cs.tab.bosses",
    "crafting": "cs.tab.crafting",
    "glossary": "cs.tab.glossary",
}

_EMPTY_TEXT: dict[str, str] = {
    "tr": "Bu sekmede aramayla eşleşen kayıt yok.",
    "en": "No entries match this search in this tab.",
    "fr": "Aucune entrée ne correspond à cette recherche dans cet onglet.",
    "de": "Keine Einträge entsprechen dieser Suche in diesem Tab.",
    "pt": "Nenhuma entrada corresponde a esta busca nesta aba.",
    "ru": "В этой вкладке нет записей, соответствующих поиску.",
    "th": "ไม่พบรายการที่ตรงกับการค้นหาในแท็บนี้",
    "zh-tw": "此分頁中沒有符合搜尋的項目。",
    "zh": "此标签页中没有匹配搜索的条目。",
    "es": "Ninguna entrada coincide con esta búsqueda en esta pestaña.",
    "ko": "이 탭에서 검색과 일치하는 항목이 없습니다.",
    "ja": "このタブに検索条件に一致する項目はありません。",
}

_CACHE: dict[str, Any] = {"path": None, "mtime_ns": None, "data": None}


def load_cheatsheets() -> dict[str, Any]:
    """Çevrimdışı `cheatsheets.json` verisini yükler ve path/mtime bazlı önbelleğe alır."""
    from ..data_updater import resolve_data_file

    active_path = resolve_data_file("cheatsheets.json") or DATA_PATH
    try:
        st = active_path.stat()
        mtime_ns = st.st_mtime_ns
    except OSError:
        return {"schema_version": 1, "game_version": "1.0", "sections": {k: [] for k in SECTION_KEYS}}

    if _CACHE["data"] is not None and _CACHE["path"] == active_path and _CACHE["mtime_ns"] == mtime_ns:
        return _CACHE["data"]

    try:
        raw = json.loads(active_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Invalid cheatsheets root object")
    except Exception:
        return {"schema_version": 1, "game_version": "1.0", "sections": {k: [] for k in SECTION_KEYS}}

    _CACHE["path"] = active_path
    _CACHE["mtime_ns"] = mtime_ns
    _CACHE["data"] = raw
    return raw


def _pick_lang_text(value: Any, lang: str) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if value.get(lang):
            return str(value[lang])
        fallbacks = ("zh", "en", "tr") if lang == "zh-tw" else ("en", "tr", "zh")
        for fallback in fallbacks:
            if value.get(fallback):
                return str(value[fallback])
    return ""


def _pick_lang_list(value: Any, lang: str) -> list[str]:
    if isinstance(value, list):
        return [str(x) for x in value]
    if isinstance(value, dict):
        cand = value.get(lang)
        if isinstance(cand, list) and cand:
            return [str(x) for x in cand]
        fallbacks = ("zh", "en", "tr") if lang == "zh-tw" else ("en", "tr", "zh")
        for fallback in fallbacks:
            alt = value.get(fallback)
            if isinstance(alt, list) and alt:
                return [str(x) for x in alt]
    return []


def _norm_search(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "i").casefold().strip()


def explain_tag(tag_code: str, lang: str | None = None) -> tuple[str, str] | None:
    """Rozet/terim kodunu aktif veya verilen dilde `(başlık, açıklama)` olarak döner."""
    needle = str(tag_code or "").strip().upper()
    if not needle:
        return None
    target_lang = normalize_language(lang) if lang is not None else get_language()
    data = load_cheatsheets()
    glossary = data.get("sections", {}).get("glossary", [])
    if not isinstance(glossary, list):
        return None

    for entry in glossary:
        if not isinstance(entry, dict):
            continue
        code = str(entry.get("code", "")).strip().upper()
        aliases = {str(a).strip().upper() for a in (entry.get("aliases") or [])}
        if needle == code or needle in aliases:
            title = _pick_lang_text(entry.get("title"), target_lang)
            desc = _pick_lang_text(entry.get("description"), target_lang)
            if title or desc:
                return (title, desc)
    return None


def _hex_tint_bg(hex_color: str, alpha: float = 0.14) -> str:
    col = QColor(hex_color)
    if not col.isValid():
        col = QColor("#E6B84C")
    return f"rgba({col.red()}, {col.green()}, {col.blue()}, {alpha:.2f})"


def _hex_tint_border(hex_color: str, alpha: float = 0.55) -> str:
    col = QColor(hex_color)
    if not col.isValid():
        col = QColor("#E6B84C")
    return f"rgba({col.red()}, {col.green()}, {col.blue()}, {alpha:.2f})"


def _entry_haystack(entry: dict[str, Any], section: str) -> str:
    parts: list[str] = []
    if section == "glossary":
        parts.append(str(entry.get("code", "")))
        parts.extend(str(a) for a in (entry.get("aliases") or []))
        for v in (entry.get("title") or {}).values():
            parts.append(str(v))
        for v in (entry.get("description") or {}).values():
            parts.append(str(v))
    else:
        parts.append(str(entry.get("tag", "")))
        parts.append(str(entry.get("id", "")))
        parts.extend(str(k) for k in (entry.get("keywords") or []))
        for v in (entry.get("title") or {}).values():
            parts.append(str(v))
        for v in (entry.get("subtitle") or {}).values():
            parts.append(str(v))
        bullets = entry.get("bullets") or {}
        if isinstance(bullets, dict):
            for lst in bullets.values():
                if isinstance(lst, list):
                    parts.extend(str(b) for b in lst)
    return _norm_search(" ".join(parts))


def _build_entry_card(entry: dict[str, Any], section: str, lang: str) -> QFrame:
    accent = str(entry.get("accent") or "#E6B84C")
    card = QFrame()
    card.setObjectName("CsCard")
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    card.setStyleSheet(
        "QFrame#CsCard {"
        "  background-color: #151A25;"
        "  border: 1px solid #2A3245;"
        "  border-radius: 7px;"
        "}"
        "QFrame#CsCard:hover {"
        "  border-color: #6E5623;"
        "  background-color: #181E2B;"
        "}"
        "QFrame#CsCard QLabel {"
        "  background: transparent;"
        "  border: none;"
        "}"
    )

    lay = QVBoxLayout(card)
    lay.setContentsMargins(11, 9, 11, 9)
    lay.setSpacing(4)

    top_row = QHBoxLayout()
    top_row.setContentsMargins(0, 0, 0, 0)
    top_row.setSpacing(8)

    badge_text = str(entry.get("code") if section == "glossary" else entry.get("tag") or "").strip()
    if badge_text:
        badge = QLabel(badge_text)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        badge.setStyleSheet(
            f"background-color: {_hex_tint_bg(accent, 0.16)};"
            f"border: 1px solid {_hex_tint_border(accent, 0.62)};"
            "border-radius: 4px;"
            f"color: {accent};"
            "font-size: 10px;"
            "font-weight: 700;"
            "padding: 2px 7px;"
        )
        top_row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)

    title_lbl = QLabel(_pick_lang_text(entry.get("title"), lang))
    title_lbl.setWordWrap(True)
    title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    title_lbl.setStyleSheet("color: #F4E6C1; font-size: 12px; font-weight: 700;")
    top_row.addWidget(title_lbl, 1)
    lay.addLayout(top_row)

    if section == "glossary":
        desc_lbl = QLabel(_pick_lang_text(entry.get("description"), lang))
        desc_lbl.setWordWrap(True)
        desc_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        desc_lbl.setStyleSheet("color: #C7D0E4; font-size: 11px; padding-top: 1px;")
        lay.addWidget(desc_lbl)
    else:
        sub_text = _pick_lang_text(entry.get("subtitle"), lang)
        if sub_text:
            sub_lbl = QLabel(sub_text)
            sub_lbl.setWordWrap(True)
            sub_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            sub_lbl.setStyleSheet(f"color: {accent}; font-size: 10px; font-weight: 600;")
            lay.addWidget(sub_lbl)

        for bullet in _pick_lang_list(entry.get("bullets"), lang):
            b_lbl = QLabel(f"• {bullet}")
            b_lbl.setWordWrap(True)
            b_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            b_lbl.setStyleSheet("color: #CFD7E8; font-size: 11px;")
            lay.addWidget(b_lbl)

    return card


class CheatSheetOverlay(QWidget):
    """Sürüklenebilir, her zaman üstte duran koyu-altın PoE 2 1.0 hızlı kılavuz penceresi."""

    DEFAULT_WIDTH = 560
    DEFAULT_HEIGHT = 520

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: dict[str, Any] = load_cheatsheets()
        self._drag_offset: QPoint | None = None
        self._last_size = (self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)
        self._section_counts: dict[str, int] = {k: 0 for k in SECTION_KEYS}
        self._tab_scrolls: dict[str, QScrollArea] = {}
        self._tab_containers: dict[str, QVBoxLayout] = {}
        self._positioned_once = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(460, 400)
        self.resize(self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)

        self._build_ui()
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.activated.connect(self.close)
        self.retranslate_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(0)

        self.root = QFrame()
        self.root.setObjectName("CsRoot")
        self.root.setStyleSheet(
            "QFrame#CsRoot {"
            "  background-color: rgba(14, 17, 25, 246);"
            "  border: 1px solid #9D7A2F;"
            "  border-radius: 10px;"
            "}"
            "QFrame#CsHeader {"
            "  background-color: #151A26;"
            "  border-bottom: 1px solid #352B17;"
            "  border-top-left-radius: 9px;"
            "  border-top-right-radius: 9px;"
            "}"
            "QFrame#CsHeader QLabel {"
            "  background: transparent;"
            "}"
            "QPushButton#CsCloseBtn {"
            "  background-color: #1C2232;"
            "  border: 1px solid #343F5A;"
            "  border-radius: 5px;"
            "  color: #D9DFEE;"
            "  font-size: 13px;"
            "  font-weight: 700;"
            "  padding: 0px;"
            "}"
            "QPushButton#CsCloseBtn:hover {"
            "  background-color: #3A1F24;"
            "  border-color: #D4656F;"
            "  color: #FFD6DA;"
            "}"
            "QLineEdit#CsSearch {"
            "  background-color: #10141F;"
            "  border: 1px solid #333E57;"
            "  border-radius: 6px;"
            "  color: #E7EAF2;"
            "  font-size: 12px;"
            "  padding: 6px 10px;"
            "}"
            "QLineEdit#CsSearch:focus {"
            "  border-color: #D4A43C;"
            "}"
            "QTabWidget#CsTabs::pane {"
            "  border: 1px solid #2A3245;"
            "  border-radius: 7px;"
            "  background-color: #0E121B;"
            "  top: -1px;"
            "}"
            "QTabBar::tab {"
            "  background-color: #141926;"
            "  border: 1px solid #2A3245;"
            "  border-bottom: none;"
            "  border-top-left-radius: 6px;"
            "  border-top-right-radius: 6px;"
            "  color: #9DA7BE;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 6px 11px;"
            "  margin-right: 3px;"
            "}"
            "QTabBar::tab:selected {"
            "  background-color: #211C11;"
            "  border-color: #9D7A2F;"
            "  color: #F5CF76;"
            "}"
            "QTabBar::tab:hover:!selected {"
            "  background-color: #1C2334;"
            "  color: #E0E6F3;"
            "}"
            "QScrollArea#CsScroll {"
            "  border: none;"
            "  background: transparent;"
            "}"
            "QWidget#CsScrollBody {"
            "  background: transparent;"
            "}"
            "QScrollBar:vertical {"
            "  background: #0F131D;"
            "  width: 7px;"
            "  margin: 2px 0px;"
            "  border-radius: 3px;"
            "}"
            "QScrollBar::handle:vertical {"
            "  background: #3B4662;"
            "  min-height: 24px;"
            "  border-radius: 3px;"
            "}"
            "QScrollBar::handle:vertical:hover {"
            "  background: #C89B3C;"
            "}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {"
            "  height: 0px;"
            "}"
        )
        outer.addWidget(self.root)

        root_v = QVBoxLayout(self.root)
        root_v.setContentsMargins(0, 0, 0, 0)
        root_v.setSpacing(0)

        # Sürüklenebilir başlık çubuğu
        self.header = QFrame()
        self.header.setObjectName("CsHeader")
        self.header.setCursor(Qt.CursorShape.SizeAllCursor)
        self.header.setFixedHeight(40)
        hdr = QHBoxLayout(self.header)
        hdr.setContentsMargins(12, 0, 8, 0)
        hdr.setSpacing(8)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(create_exalt_icon(20).pixmap(20, 20))
        hdr.addWidget(self.icon_lbl)

        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet("color: #F5CF76; font-size: 13px; font-weight: 700;")
        hdr.addWidget(self.title_lbl, 1)

        game_ver = str(self._data.get("game_version") or "1.0")
        self.patch_badge = QLabel(f"PoE 2 v{game_ver}")
        self.patch_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.patch_badge.setFixedHeight(22)
        self.patch_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.patch_badge.setStyleSheet(
            "background-color: #241D11;"
            "border: 1px solid #6E5623;"
            "border-radius: 4px;"
            "color: #E6B84C;"
            "font-size: 10px;"
            "font-weight: 700;"
            "padding: 0px 7px;"
        )
        hdr.addWidget(self.patch_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("CsCloseBtn")
        self.close_btn.setFixedSize(26, 26)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        hdr.addWidget(self.close_btn)
        root_v.addWidget(self.header)

        # İçerik alanı
        body = QVBoxLayout()
        body.setContentsMargins(10, 10, 10, 6)
        body.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("CsSearch")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        body.addWidget(self.search_edit)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("CsTabs")
        self.tabs.setDocumentMode(False)
        for sec in SECTION_KEYS:
            scroll = QScrollArea()
            scroll.setObjectName("CsScroll")
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            holder = QWidget()
            holder.setObjectName("CsScrollBody")
            vlay = QVBoxLayout(holder)
            vlay.setContentsMargins(8, 8, 8, 8)
            vlay.setSpacing(7)
            scroll.setWidget(holder)
            self._tab_scrolls[sec] = scroll
            self._tab_containers[sec] = vlay
            self.tabs.addTab(scroll, sec)
        body.addWidget(self.tabs, 1)

        root_v.addLayout(body, 1)

        # Alt boyutlandırma tutamacı
        foot = QHBoxLayout()
        foot.setContentsMargins(10, 0, 4, 3)
        foot.setSpacing(4)
        self.league_lbl = QLabel(str(self._data.get("league") or "Conquerors of Wraeclast"))
        self.league_lbl.setStyleSheet("color: #6B758E; font-size: 10px; background: transparent;")
        foot.addWidget(self.league_lbl, 1)
        self.size_grip = QSizeGrip(self)
        self.size_grip.setStyleSheet("background: transparent;")
        foot.addWidget(self.size_grip, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        root_v.addLayout(foot)

    def active_section(self) -> str:
        idx = self.tabs.currentIndex()
        if 0 <= idx < len(SECTION_KEYS):
            return SECTION_KEYS[idx]
        return SECTION_KEYS[0]

    def visible_card_count(self, section: str | None = None) -> int:
        sec = section or self.active_section()
        return int(self._section_counts.get(sec, 0))

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _update_tab_labels(self, filtering: bool) -> None:
        for idx, sec in enumerate(SECTION_KEYS):
            base = t(_TAB_LOCALE_KEYS[sec]).replace("&", "&&")
            if filtering:
                count = self._section_counts.get(sec, 0)
                self.tabs.setTabText(idx, f"{base} ({count})")
            else:
                self.tabs.setTabText(idx, base)

    def _apply_filter(self) -> None:
        lang = get_language()
        query = _norm_search(self.search_edit.text())
        tokens = [tok for tok in query.split() if tok]
        filtering = bool(tokens)
        sections = self._data.get("sections", {})

        for sec in SECTION_KEYS:
            vlay = self._tab_containers[sec]
            self._clear_layout(vlay)
            entries = sections.get(sec, [])
            if not isinstance(entries, list):
                entries = []

            matched = 0
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if tokens:
                    hay = _entry_haystack(entry, sec)
                    if not all(tok in hay for tok in tokens):
                        continue
                vlay.addWidget(_build_entry_card(entry, sec, lang))
                matched += 1

            self._section_counts[sec] = matched
            if matched == 0:
                empty_lbl = QLabel(_EMPTY_TEXT.get(lang, _EMPTY_TEXT["en"]))
                empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty_lbl.setWordWrap(True)
                empty_lbl.setStyleSheet(
                    "color: #7D88A3; font-size: 12px; padding: 36px 16px; background: transparent;"
                )
                vlay.addWidget(empty_lbl)
            vlay.addStretch(1)
            vlay.activate()

            scroll = self._tab_scrolls[sec]
            holder = scroll.widget()
            if holder is not None:
                holder.updateGeometry()
            scroll.verticalScrollBar().setValue(0)

        self._update_tab_labels(filtering)

    def retranslate_ui(self) -> None:
        """Arayüz etiketlerini ve kart metinlerini aktif dile göre yeniler."""
        self._data = load_cheatsheets()
        title = t("cs.title")
        self.setWindowTitle(title)
        self.title_lbl.setText(title)
        self.setToolTip(t("cs.open_tip"))
        self.search_edit.setPlaceholderText(t("cs.search_ph"))
        self._apply_filter()

    def _center_on_screen_once(self) -> None:
        if self._positioned_once:
            return
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.center().x() - self.width() // 2
            y = geo.center().y() - self.height() // 2
            self.move(max(geo.left() + 8, x), max(geo.top() + 8, y))
        self._positioned_once = True

    def open_section(self, section: str = "", query: str = "") -> None:
        """İstenen sekmeyi ve/veya arama filtresini açıp pencereyi öne getirir."""
        self._data = load_cheatsheets()
        sec_norm = str(section or "").strip().lower()
        target_idx: int | None = None
        if sec_norm in SECTION_KEYS:
            target_idx = SECTION_KEYS.index(sec_norm)

        self.search_edit.blockSignals(True)
        self.search_edit.setText(str(query or ""))
        self.search_edit.blockSignals(False)
        self._apply_filter()

        if target_idx is not None:
            self.tabs.setCurrentIndex(target_idx)
        elif query.strip():
            # Belirli bir sekme istenmediyse önce tam rozet eşleşmesinde Sözlük'e git,
            # yoksa eşleşmesi olan ilk sekmeye atla
            if explain_tag(query.strip()) is not None and self._section_counts.get("glossary", 0) > 0:
                self.tabs.setCurrentIndex(SECTION_KEYS.index("glossary"))
            elif self.visible_card_count(self.active_section()) == 0:
                for idx, sec in enumerate(SECTION_KEYS):
                    if self._section_counts.get(sec, 0) > 0:
                        self.tabs.setCurrentIndex(idx)
                        break

        w, h = self._last_size
        self.resize(w, h)
        self._center_on_screen_once()
        self.show()
        self.raise_()
        self.activateWindow()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._last_size = (self.width(), self.height())

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.header.geometry().contains(self.root.mapFromParent(event.position().toPoint()))
        ):
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)
