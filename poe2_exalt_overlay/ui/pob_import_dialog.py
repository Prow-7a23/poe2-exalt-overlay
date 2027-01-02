"""PoE 2 Dark/Gold dialogs for 1-click / manual PoB2 character import, management, and character naming."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import t
from .theme import DARK_QSS


class PoBCharacterNameDialog(QDialog):
    """Compact dark/gold prompt used when a PoB2 code lacks an explicit character name."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        default_name: str = "",
        char_class: str = "",
        level: int = 1,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("char.pob.name_dlg_title"))
        self.setModal(True)
        self.setMinimumWidth(380)
        self.setStyleSheet(DARK_QSS)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        card = QFrame()
        card.setObjectName("SurfaceCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(12, 10, 12, 10)
        c_lay.setSpacing(8)

        cls_disp = (char_class or "PoE 2").strip()
        desc_lbl = QLabel(
            t("char.pob.name_dlg_desc", char_class=cls_disp, level=max(1, int(level or 1)))
        )
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet("color:#D5DCEB;font-size:11px;background:transparent;")
        c_lay.addWidget(desc_lbl)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(t("char.pob.name_dlg_ph"))
        self.name_edit.setText((default_name or "").strip())
        self.name_edit.selectAll()
        self.name_edit.returnPressed.connect(self._on_accept)
        c_lay.addWidget(self.name_edit)

        lay.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self.cancel_btn = QPushButton(t("char.pob.cancel_btn"))
        self.cancel_btn.setFixedHeight(27)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.ok_btn = QPushButton(t("char.pob.name_dlg_save"))
        self.ok_btn.setObjectName("GoldButton")
        self.ok_btn.setFixedHeight(27)
        self.ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ok_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(self.ok_btn)

        lay.addLayout(btn_row)

    def _on_accept(self) -> None:
        if self.chosen_name():
            self.accept()

    def chosen_name(self) -> str:
        return self.name_edit.text().strip()


def prompt_pob_character_name(
    parent: QWidget | None,
    *,
    default_name: str = "",
    char_class: str = "",
    level: int = 1,
) -> str:
    """Open `PoBCharacterNameDialog` and return the chosen character name (or `''` on cancel)."""
    dlg = PoBCharacterNameDialog(
        parent,
        default_name=default_name,
        char_class=char_class,
        level=level,
    )
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.chosen_name()
    return ""


class PoBImportDialog(QDialog):
    """Modal guide, manual paste box, and saved-PoB-character manager."""

    import_submitted = Signal(str)
    open_ninja_requested = Signal()
    delete_character_requested = Signal(str)
    open_oauth_settings_requested = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        saved_characters: list[Any] | None = None,
        selected_identifier: str = "",
        show_oauth_shortcut: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("char.pob.dlg_title"))
        self.setModal(True)
        self.setMinimumWidth(500)
        self.setStyleSheet(DARK_QSS)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)

        # 1) Step-by-step guide + poe.ninja shortcut
        guide_card = QFrame()
        guide_card.setObjectName("GoldCard")
        g_lay = QVBoxLayout(guide_card)
        g_lay.setContentsMargins(12, 10, 12, 10)
        g_lay.setSpacing(7)

        self.hdr_lbl = QLabel(t("char.pob.dlg_hdr"))
        self.hdr_lbl.setStyleSheet(
            "color:#F3CA63;font-size:13px;font-weight:800;background:transparent;"
        )
        g_lay.addWidget(self.hdr_lbl)

        self.guide_lbl = QLabel(t("char.pob.dlg_steps"))
        self.guide_lbl.setWordWrap(True)
        self.guide_lbl.setStyleSheet(
            "color:#CBD3E6;font-size:11px;line-height:1.4;background:transparent;"
        )
        g_lay.addWidget(self.guide_lbl)

        g_btn_row = QHBoxLayout()
        g_btn_row.setSpacing(8)
        self.open_ninja_btn = QPushButton(t("char.sync.ninja_btn"))
        self.open_ninja_btn.setObjectName("GoldOutlineBtn")
        self.open_ninja_btn.setFixedHeight(26)
        self.open_ninja_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_ninja_btn.clicked.connect(self.open_ninja_requested.emit)
        g_btn_row.addWidget(self.open_ninja_btn)
        g_btn_row.addStretch(1)
        g_lay.addLayout(g_btn_row)
        outer.addWidget(guide_card)

        # 2) Manual paste / share link input
        input_card = QFrame()
        input_card.setObjectName("SurfaceCard")
        i_lay = QVBoxLayout(input_card)
        i_lay.setContentsMargins(12, 10, 12, 10)
        i_lay.setSpacing(7)

        self.input_lbl = QLabel(t("char.pob.input_lbl"))
        self.input_lbl.setWordWrap(True)
        self.input_lbl.setStyleSheet(
            "color:#E7EAF2;font-size:11px;font-weight:700;background:transparent;"
        )
        i_lay.addWidget(self.input_lbl)

        self.code_edit = QLineEdit()
        self.code_edit.setClearButtonEnabled(True)
        self.code_edit.setPlaceholderText(t("char.pob.input_ph"))
        self.code_edit.returnPressed.connect(self._on_submit_clicked)
        i_lay.addWidget(self.code_edit)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.paste_clip_btn = QPushButton(t("char.pob.paste_clip_btn"))
        self.paste_clip_btn.setObjectName("GoldOutlineBtn")
        self.paste_clip_btn.setFixedHeight(27)
        self.paste_clip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_clip_btn.clicked.connect(self._on_paste_from_clipboard)
        act_row.addWidget(self.paste_clip_btn)

        self.submit_btn = QPushButton(t("char.pob.submit_btn"))
        self.submit_btn.setObjectName("GoldButton")
        self.submit_btn.setFixedHeight(27)
        self.submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.submit_btn.clicked.connect(self._on_submit_clicked)
        act_row.addWidget(self.submit_btn, 1)
        i_lay.addLayout(act_row)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
        self.status_lbl.hide()
        i_lay.addWidget(self.status_lbl)
        outer.addWidget(input_card)

        # 3) Saved PoB characters management (delete unwanted characters)
        self.saved_card = QFrame()
        self.saved_card.setObjectName("SurfaceCard")
        s_lay = QVBoxLayout(self.saved_card)
        s_lay.setContentsMargins(12, 9, 12, 9)
        s_lay.setSpacing(6)

        self.saved_lbl = QLabel(t("char.pob.saved_lbl"))
        self.saved_lbl.setStyleSheet(
            "color:#E3C26E;font-size:11px;font-weight:700;background:transparent;"
        )
        s_lay.addWidget(self.saved_lbl)

        s_row = QHBoxLayout()
        s_row.setSpacing(8)
        self.saved_combo = QComboBox()
        self.saved_combo.setFixedHeight(26)
        s_row.addWidget(self.saved_combo, 1)

        self.delete_btn = QPushButton(t("char.pob.delete_btn"))
        self.delete_btn.setFixedHeight(26)
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.setStyleSheet(
            "QPushButton { background:#2A1418; border:1px solid #7A323B; border-radius:5px; "
            "color:#F8A5AD; font-size:11px; font-weight:700; padding:2px 10px; }"
            "QPushButton:hover { background:#3D1B22; border-color:#F46060; color:#FFFFFF; }"
            "QPushButton:disabled { background:#181B24; border-color:#2D3344; color:#646D82; }"
        )
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        s_row.addWidget(self.delete_btn)
        s_lay.addLayout(s_row)
        outer.addWidget(self.saved_card)

        # 4) Footer: Optional GGG OAuth 2.1 (Beta) jump + Close
        foot_row = QHBoxLayout()
        foot_row.setSpacing(8)
        self.oauth_settings_btn = QPushButton(t("char.pob.oauth_settings_btn"))
        self.oauth_settings_btn.setObjectName("ChipButton")
        self.oauth_settings_btn.setFixedHeight(26)
        self.oauth_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.oauth_settings_btn.clicked.connect(self._on_oauth_settings_clicked)
        self.oauth_settings_btn.setVisible(bool(show_oauth_shortcut))
        foot_row.addWidget(self.oauth_settings_btn)
        foot_row.addStretch(1)

        self.close_btn = QPushButton(t("char.pob.close_btn"))
        self.close_btn.setFixedHeight(26)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.reject)
        foot_row.addWidget(self.close_btn)
        outer.addStretch(1)
        outer.addLayout(foot_row)

        self.set_saved_pob_characters(saved_characters or [], selected_identifier=selected_identifier)

    def set_saved_pob_characters(
        self,
        characters: list[Any],
        *,
        selected_identifier: str = "",
    ) -> None:
        pob_only = [
            ch
            for ch in (characters or [])
            if str(getattr(ch, "id", "") or "").lower().startswith("pob:")
            or not str(getattr(ch, "id", "") or "").strip()
        ]
        self.saved_combo.clear()
        for ch in pob_only:
            cname = str(getattr(ch, "name", "") or "").strip()
            if not cname:
                continue
            cid = str(getattr(ch, "id", "") or "").strip() or f"pob:{cname}"
            label = (
                ch.display_label()
                if hasattr(ch, "display_label")
                else f"{cname} (Lv{int(getattr(ch, 'level', 1) or 1)})"
            )
            self.saved_combo.addItem(label, cid)

        has_any = self.saved_combo.count() > 0
        self.saved_card.setVisible(has_any)
        self.delete_btn.setEnabled(has_any)
        if has_any and selected_identifier:
            idx = self.saved_combo.findData(selected_identifier)
            if idx < 0 and not selected_identifier.lower().startswith("pob:"):
                idx = self.saved_combo.findData(f"pob:{selected_identifier}")
            if idx >= 0:
                self.saved_combo.setCurrentIndex(idx)

    def set_busy(self, busy: bool) -> None:
        self.submit_btn.setEnabled(not busy)
        self.paste_clip_btn.setEnabled(not busy)
        self.code_edit.setEnabled(not busy)
        self.delete_btn.setEnabled((not busy) and self.saved_combo.count() > 0)

    def set_status(self, message: str, *, ok: bool | None = None) -> None:
        msg = (message or "").strip()
        if not msg:
            self.status_lbl.hide()
            return
        if ok is True:
            color = "#6EE7A8"
        elif ok is False:
            color = "#F46060"
        else:
            color = "#F3CA63"
        self.status_lbl.setStyleSheet(
            f"color:{color};font-size:11px;font-weight:600;background:transparent;"
        )
        self.status_lbl.setText(msg)
        self.status_lbl.show()

    def _on_paste_from_clipboard(self) -> None:
        app = QApplication.instance()
        clip_txt = (app.clipboard().text() if app is not None else "") or ""
        clean = clip_txt.strip()
        if not clean:
            self.set_status(t("char.pob.clip_empty"), ok=False)
            return
        self.code_edit.setText(clean)
        self._on_submit_clicked()

    def _on_submit_clicked(self) -> None:
        raw = self.code_edit.text().strip()
        if not raw:
            self.set_status(t("char.pob.input_empty"), ok=False)
            return
        self.import_submitted.emit(raw)

    def _on_delete_clicked(self) -> None:
        ident = str(self.saved_combo.currentData() or "").strip()
        if ident:
            self.delete_character_requested.emit(ident)

    def _on_oauth_settings_clicked(self) -> None:
        self.open_oauth_settings_requested.emit()
        self.close()
