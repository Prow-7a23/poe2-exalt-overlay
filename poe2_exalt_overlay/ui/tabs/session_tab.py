"""PoE 2 Client.txt live mapping session tracker tab widget."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...i18n import t
from ...session_tracker import SessionSnapshot, ZoneVisit


def _format_timer(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _format_zone_time(ts: float) -> str:
    if ts <= 0:
        return "—"
    try:
        return datetime.fromtimestamp(ts).strftime("%H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return "—"


class _KpiCard(QFrame):
    """Compact dark KPI card styled with theme.py SurfaceCard."""

    def __init__(self, value_color: str = "#F3CA63", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SurfaceCard")
        self.setMinimumWidth(116)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(2)

        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet(
            "background: transparent; color: #8E97AD; font-size: 11px; font-weight: 600;"
        )
        lay.addWidget(self.title_lbl)

        self.value_lbl = QLabel("—")
        self.value_lbl.setStyleSheet(
            f"background: transparent; color: {value_color}; font-size: 18px; font-weight: 700;"
        )
        lay.addWidget(self.value_lbl)

        self.sub_lbl = QLabel("")
        self.sub_lbl.setStyleSheet(
            "background: transparent; color: #7C87A1; font-size: 11px; font-weight: 500;"
        )
        lay.addWidget(self.sub_lbl)

    def set_value_color(self, color_hex: str) -> None:
        self.value_lbl.setStyleSheet(
            f"background: transparent; color: {color_hex}; font-size: 18px; font-weight: 700;"
        )


def _path_basename(path_str: str) -> str:
    """Extract filename from both Windows and POSIX paths."""
    cleaned = path_str.strip().rstrip("/\\")
    if not cleaned:
        return ""
    sep_idx = max(cleaned.rfind("/"), cleaned.rfind("\\"))
    return cleaned[sep_idx + 1 :] if sep_idx >= 0 else cleaned


class SessionTabWidget(QWidget):
    """Live mapping session tab: controls, 5 KPI cards, and recent zones table."""

    toggle_running_requested = Signal(bool)
    reset_requested = Signal()
    client_log_path_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._snapshot: SessionSnapshot = SessionSnapshot()
        self._log_path: str = ""
        self._div_rate: float = 0.0

        self._build_ui()
        self.retranslate_ui()
        self._render_snapshot()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Header controls card
        hdr_card = QFrame()
        hdr_card.setObjectName("SurfaceCard")
        hdr_lay = QHBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(12, 8, 12, 8)
        hdr_lay.setSpacing(8)

        self.toggle_btn = QPushButton()
        self.toggle_btn.setObjectName("GoldButton")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.setMinimumWidth(96)
        self.toggle_btn.clicked.connect(self._on_toggle_clicked)
        hdr_lay.addWidget(self.toggle_btn)

        self.reset_btn = QPushButton()
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.clicked.connect(self.reset_requested.emit)
        hdr_lay.addWidget(self.reset_btn)

        self.elapsed_pill = QLabel("00:00")
        self.elapsed_pill.setObjectName("GoldPill")
        hdr_lay.addWidget(self.elapsed_pill)

        hdr_lay.addStretch(1)

        self.log_status_lbl = QLabel()
        self.log_status_lbl.setObjectName("BadgePill")
        self.log_status_lbl.setMaximumWidth(280)
        hdr_lay.addWidget(self.log_status_lbl)

        self.browse_btn = QPushButton()
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.clicked.connect(self._on_browse_clicked)
        hdr_lay.addWidget(self.browse_btn)

        root.addWidget(hdr_card)

        # 5 compact KPI cards
        kpi_row = QHBoxLayout()
        kpi_row.setContentsMargins(0, 0, 0, 0)
        kpi_row.setSpacing(8)

        self.card_map = _KpiCard("#F3CA63")
        self.card_maps_hr = _KpiCard("#7CE0FF")
        self.card_div_hr = _KpiCard("#6EE7A8")
        self.card_hideout = _KpiCard("#D7BE7A")
        self.card_deaths = _KpiCard("#6EE7A8")

        for card in (
            self.card_map,
            self.card_maps_hr,
            self.card_div_hr,
            self.card_hideout,
            self.card_deaths,
        ):
            kpi_row.addWidget(card, 1)

        root.addLayout(kpi_row)

        # Recent zones table card
        table_card = QFrame()
        table_card.setObjectName("SurfaceCard")
        table_lay = QVBoxLayout(table_card)
        table_lay.setContentsMargins(10, 10, 10, 10)
        table_lay.setSpacing(6)

        self.zones_table = QTableWidget(0, 5)
        self.zones_table.setAlternatingRowColors(True)
        self.zones_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.zones_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.zones_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.zones_table.setShowGrid(True)
        self.zones_table.verticalHeader().setVisible(False)
        self.zones_table.verticalHeader().setDefaultSectionSize(26)

        header = self.zones_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setMinimumSectionSize(54)

        table_lay.addWidget(self.zones_table, 1)
        root.addWidget(table_card, 1)

    def _on_toggle_clicked(self) -> None:
        want_running = not self._snapshot.is_running
        self.toggle_running_requested.emit(want_running)

    def _on_browse_clicked(self) -> None:
        start_dir = str(Path(self._log_path).parent) if self._log_path else ""
        selected, _ = QFileDialog.getOpenFileName(
            self,
            t("dash.session.browse"),
            start_dir,
            "Client.txt (*.txt);;All Files (*)",
        )
        if selected:
            self._log_path = selected
            self._update_log_status()
            self.client_log_path_changed.emit(selected)

    def _update_log_status(self) -> None:
        path_str = (self._log_path or "").strip()
        if path_str:
            name = _path_basename(path_str) or path_str
            self.log_status_lbl.setText(f"● {name}")
            self.log_status_lbl.setToolTip(path_str)
            self.log_status_lbl.setStyleSheet(
                "background-color: #12281D; border: 1px solid #2E8B57;"
                " border-radius: 4px; padding: 3px 10px; color: #6EE7A8; font-size: 11px; font-weight: 600;"
            )
        else:
            self.log_status_lbl.setText(f"● {t('dash.session.log_missing')}")
            self.log_status_lbl.setToolTip("")
            self.log_status_lbl.setStyleSheet(
                "background-color: #2A2013; border: 1px solid #916A28;"
                " border-radius: 4px; padding: 3px 10px; color: #F3CA63; font-size: 11px; font-weight: 600;"
            )

    def _render_snapshot(self) -> None:
        snap = self._snapshot
        self.toggle_btn.setText(t("dash.session.pause" if snap.is_running else "dash.session.start"))
        self.elapsed_pill.setText(_format_timer(snap.elapsed_s))

        # Active Map KPI
        map_name = snap.active_map_name or "—"
        if len(map_name) > 18:
            map_display = map_name[:17] + "…"
        else:
            map_display = map_name
        self.card_map.value_lbl.setText(map_display)
        self.card_map.value_lbl.setToolTip(snap.active_map_name)
        map_sub = _format_timer(snap.active_map_elapsed_s) if snap.active_map_name else "—"
        if snap.active_map_level is not None and snap.active_map_name:
            map_sub = f"Lv {snap.active_map_level} · {map_sub}"
        self.card_map.sub_lbl.setText(map_sub)

        # Maps / hr KPI
        self.card_maps_hr.value_lbl.setText(f"{snap.maps_per_hour:.1f}")
        self.card_maps_hr.sub_lbl.setText(f"Σ {snap.maps_completed}")

        # Div / hr KPI
        rate = self._div_rate if self._div_rate > 0 else snap.divine_rate
        if rate > 0 and snap.elapsed_s >= 1.0:
            div_hr = (snap.exalted_earned / rate) * 3600.0 / snap.elapsed_s
        else:
            div_hr = snap.div_per_hour
        self.card_div_hr.value_lbl.setText(f"{div_hr:.2f}")
        self.card_div_hr.sub_lbl.setText(f"{snap.exalted_earned:.1f} Ex")

        # Hideout % KPI
        self.card_hideout.value_lbl.setText(f"{snap.hideout_pct:.1f}%")
        self.card_hideout.sub_lbl.setText(_format_timer(snap.hideout_s))

        # Deaths KPI
        self.card_deaths.value_lbl.setText(str(snap.deaths))
        self.card_deaths.set_value_color("#F48B8B" if snap.deaths > 0 else "#6EE7A8")
        self.card_deaths.sub_lbl.setText(f"+{snap.levels_gained} Lv" if snap.levels_gained > 0 else "—")

        self._render_zones_table(snap.recent_zones)
        self._update_log_status()

    def _render_zones_table(self, zones: list[ZoneVisit]) -> None:
        # Display newest first
        rows = list(reversed(zones))
        self.zones_table.setRowCount(len(rows))
        for r_idx, visit in enumerate(rows):
            time_item = QTableWidgetItem(_format_zone_time(visit.entered_at))
            time_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            prefix = "◈ " if visit.is_hideout else ("⌂ " if visit.is_town else ("◆ " if visit.is_map else ""))
            zone_item = QTableWidgetItem(f"{prefix}{visit.zone_name}")
            if visit.area_id and visit.area_id != visit.zone_name:
                zone_item.setToolTip(f"{visit.zone_name} ({visit.area_id})")

            dur_item = QTableWidgetItem(_format_timer(visit.duration_s))
            dur_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            lv_item = QTableWidgetItem(str(visit.area_level) if visit.area_level is not None else "—")
            lv_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            deaths_item = QTableWidgetItem(str(visit.deaths) if visit.deaths > 0 else "0")
            deaths_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            if visit.deaths > 0:
                deaths_item.setForeground(QBrush(QColor("#F48B8B")))
                zone_item.setForeground(QBrush(QColor("#F7B3B3")))
            elif visit.is_hideout or visit.is_town:
                muted = QBrush(QColor("#8E97AD"))
                zone_item.setForeground(muted)
                dur_item.setForeground(muted)
            elif visit.is_map:
                zone_item.setForeground(QBrush(QColor("#F5CF76")))

            self.zones_table.setItem(r_idx, 0, time_item)
            self.zones_table.setItem(r_idx, 1, zone_item)
            self.zones_table.setItem(r_idx, 2, dur_item)
            self.zones_table.setItem(r_idx, 3, lv_item)
            self.zones_table.setItem(r_idx, 4, deaths_item)

    def update_snapshot(self, snap: SessionSnapshot, log_path: str | None = None) -> None:
        self._snapshot = snap
        if log_path is not None:
            self._log_path = log_path
        self._render_snapshot()

    def set_div_rate(self, rate: float) -> None:
        self._div_rate = max(0.0, float(rate)) if rate else 0.0
        self._render_snapshot()

    def retranslate_ui(self) -> None:
        self.toggle_btn.setText(
            t("dash.session.pause" if self._snapshot.is_running else "dash.session.start")
        )
        self.reset_btn.setText(t("dash.session.reset"))
        self.browse_btn.setText(t("dash.session.browse"))
        self.card_map.title_lbl.setText(t("dash.session.kpi.map"))
        self.card_maps_hr.title_lbl.setText(t("dash.session.kpi.maps_hr"))
        self.card_div_hr.title_lbl.setText(t("dash.session.kpi.div_hr"))
        self.card_hideout.title_lbl.setText(t("dash.session.kpi.hideout"))
        self.card_deaths.title_lbl.setText(t("dash.session.kpi.deaths"))
        self.zones_table.setHorizontalHeaderLabels(
            [
                t("dash.session.col.time"),
                t("dash.session.col.zone"),
                t("dash.session.col.dur"),
                t("dash.session.col.lv"),
                t("dash.session.col.deaths"),
            ]
        )
        self._update_log_status()
