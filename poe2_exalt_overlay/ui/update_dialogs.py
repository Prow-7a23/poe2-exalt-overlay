"""Yenilikler (What's New) ve Otomatik Güncelleme (Update Available) diyalogları."""

from __future__ import annotations

import webbrowser

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..changelog import markdown_to_simple_html, render_all_changelog_html
from ..i18n import t
from ..updater import UpdateInfo
from .theme import create_exalt_icon


def _open_safe_https_url(url: QUrl) -> None:
    """Yalnızca https:// bağlantılarını harici tarayıcıda açar (file:/javascript: koruması)."""
    if url.isValid() and url.scheme().lower() == "https":
        QDesktopServices.openUrl(url)


def _fmt_size(size_bytes: int) -> str:
    if size_bytes <= 0:
        return ""
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.0f} KB"
    return f"{size_bytes} B"


class WhatsNewDialog(QDialog):
    """Açılışta veya menüden açılan Türkçe/İngilizce/Çince Yenilikler & Düzeltmeler penceresi."""

    check_updates_requested = Signal()
    dismissed = Signal(bool)  # show_whats_new checkbox value

    def __init__(
        self,
        current_version: str = __version__,
        updated_from: str = "",
        show_on_update: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.current_version = current_version
        self.updated_from = updated_from.strip()
        self.setObjectName("WhatsNewDialog")
        self.setWindowIcon(create_exalt_icon())
        self.setWindowTitle(t("whatsnew.title", ver=current_version))
        self.resize(620, 520)
        self.setMinimumSize(480, 380)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Header card
        hdr_card = QFrame()
        hdr_card.setObjectName("GoldCard")
        hdr_lay = QHBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(12, 10, 12, 10)
        hdr_lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(create_exalt_icon(40).pixmap(40, 40))
        icon_lbl.setStyleSheet("background:transparent;")
        hdr_lay.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.title_lbl = QLabel(t("whatsnew.header"))
        self.title_lbl.setStyleSheet("color:#F6DC93;font-size:15px;font-weight:700;background:transparent;")
        self.sub_lbl = QLabel(t("whatsnew.subtitle", ver=current_version))
        self.sub_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.sub_lbl)
        hdr_lay.addLayout(title_col, 1)

        ver_pill = QLabel(f"v{current_version}")
        ver_pill.setObjectName("GoldPill")
        hdr_lay.addWidget(ver_pill)
        root.addWidget(hdr_card)

        # Post-update success banner
        self.updated_banner = QFrame()
        self.updated_banner.setObjectName("SuccessBanner")
        ub_lay = QHBoxLayout(self.updated_banner)
        ub_lay.setContentsMargins(10, 6, 10, 6)
        self.updated_banner_lbl = QLabel(
            t("whatsnew.updated_banner", prev=self.updated_from, cur=current_version)
            if self.updated_from
            else ""
        )
        self.updated_banner_lbl.setStyleSheet("color:#6EE7A8;font-size:11px;font-weight:700;background:transparent;")
        ub_lay.addWidget(self.updated_banner_lbl)
        self.updated_banner.setVisible(bool(self.updated_from))
        root.addWidget(self.updated_banner)

        # Scrollable changelog body
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(_open_safe_https_url)
        self.browser.setStyleSheet(
            "QTextBrowser { background-color: #0E121B; border: 1px solid #262E40; "
            "border-radius: 6px; padding: 8px; color: #D8DFEC; }"
        )
        self.browser.setHtml(render_all_changelog_html(highlight_version=current_version))
        root.addWidget(self.browser, 1)

        # Footer controls
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.show_chk = QCheckBox(t("whatsnew.show_chk"))
        self.show_chk.setChecked(show_on_update)
        foot.addWidget(self.show_chk)
        foot.addStretch(1)

        self.check_btn = QPushButton(t("whatsnew.check_btn"))
        self.check_btn.clicked.connect(self.check_updates_requested.emit)
        foot.addWidget(self.check_btn)

        self.ok_btn = QPushButton(t("whatsnew.ok_btn"))
        self.ok_btn.setObjectName("GoldButton")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        foot.addWidget(self.ok_btn)
        root.addLayout(foot)

    def accept(self) -> None:
        self.dismissed.emit(self.show_chk.isChecked())
        super().accept()

    def reject(self) -> None:
        self.dismissed.emit(self.show_chk.isChecked())
        super().reject()


class UpdateAvailableDialog(QDialog):
    """Yeni sürüm bulunduğunda notları, ilerleme çubuğunu ve kurulum eylemlerini gösterir."""

    install_requested = Signal(object)  # UpdateInfo
    cancel_download_requested = Signal()
    skip_version_requested = Signal(str)  # latest_version

    def __init__(self, info: UpdateInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.info = info
        self._downloading = False
        self.setObjectName("UpdateAvailableDialog")
        self.setWindowIcon(create_exalt_icon())
        self.setWindowTitle(t("upd.dlg.title", ver=info.latest_version))
        self.resize(600, 500)
        self.setMinimumSize(460, 380)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Header card
        hdr = QFrame()
        hdr.setObjectName("GoldCard")
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(12, 10, 12, 10)
        hdr_lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(create_exalt_icon(40).pixmap(40, 40))
        icon_lbl.setStyleSheet("background:transparent;")
        hdr_lay.addWidget(icon_lbl)

        col = QVBoxLayout()
        col.setSpacing(3)
        self.title_lbl = QLabel(t("upd.dlg.header", ver=info.latest_version))
        self.title_lbl.setStyleSheet("color:#F6DC93;font-size:15px;font-weight:700;background:transparent;")
        self.meta_lbl = QLabel(
            t("upd.dlg.meta", cur=info.current_version, latest=info.latest_version, date=info.published_at or "—")
        )
        self.meta_lbl.setStyleSheet("color:#AEB7CC;font-size:11px;background:transparent;")
        col.addWidget(self.title_lbl)
        col.addWidget(self.meta_lbl)
        hdr_lay.addLayout(col, 1)

        badges = QVBoxLayout()
        badges.setSpacing(3)
        badges.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        kind_key = {
            "setup": "upd.kind.setup",
            "portable_zip": "upd.kind.portable",
            "legacy_exe": "upd.kind.exe",
        }.get(info.asset_kind, "upd.kind.manual")
        size_txt = _fmt_size(info.asset_size)
        kind_txt = t(kind_key) + (f" · {size_txt}" if size_txt else "")
        self.kind_pill = QLabel(kind_txt)
        self.kind_pill.setObjectName("BadgePill")
        badges.addWidget(self.kind_pill)

        if info.expected_sha256:
            sha_pill = QLabel(t("upd.dlg.sha_badge"))
            sha_pill.setStyleSheet(
                "background:#132C20;border:1px solid #2F8A5B;border-radius:4px;"
                "padding:2px 7px;color:#6EE7A8;font-size:10px;font-weight:700;"
            )
            badges.addWidget(sha_pill)
        hdr_lay.addLayout(badges)
        root.addWidget(hdr)

        # Release notes
        notes_hdr = QLabel(t("upd.dlg.notes_hdr"))
        notes_hdr.setStyleSheet("color:#CFD6E6;font-size:12px;font-weight:700;background:transparent;")
        root.addWidget(notes_hdr)

        self.notes_browser = QTextBrowser()
        self.notes_browser.setOpenExternalLinks(False)
        self.notes_browser.setOpenLinks(False)
        self.notes_browser.anchorClicked.connect(_open_safe_https_url)
        self.notes_browser.setStyleSheet(
            "QTextBrowser { background-color: #0E121B; border: 1px solid #262E40; "
            "border-radius: 6px; padding: 8px; color: #D8DFEC; }"
        )
        notes_html = markdown_to_simple_html(info.notes_markdown) or (
            f"<p style='color:#9DA7BE;'>{t('upd.dlg.no_notes')}</p>"
        )
        self.notes_browser.setHtml(notes_html)
        root.addWidget(self.notes_browser, 1)

        # Download progress bar & status
        self.progress_wrap = QFrame()
        self.progress_wrap.setObjectName("SurfaceCard")
        pw_lay = QVBoxLayout(self.progress_wrap)
        pw_lay.setContentsMargins(10, 8, 10, 8)
        pw_lay.setSpacing(5)
        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet("color:#F3CA63;font-size:11px;background:transparent;")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(16)
        self.progress_bar.setStyleSheet(
            "QProgressBar { background:#0B0E15; border:1px solid #2B3448; border-radius:4px; "
            "text-align:center; color:#F5E8C4; font-size:10px; font-weight:700; }"
            "QProgressBar::chunk { background:#C89B3C; border-radius:3px; }"
        )
        pw_lay.addWidget(self.status_lbl)
        pw_lay.addWidget(self.progress_bar)
        self.progress_wrap.setVisible(False)
        root.addWidget(self.progress_wrap)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.release_btn = QPushButton(t("upd.dlg.open_release_btn"))
        self.release_btn.clicked.connect(lambda: webbrowser.open(self.info.release_url))
        btn_row.addWidget(self.release_btn)

        self.skip_btn = QPushButton(t("upd.dlg.skip_btn"))
        self.skip_btn.clicked.connect(self._on_skip_clicked)
        btn_row.addWidget(self.skip_btn)

        btn_row.addStretch(1)

        self.later_btn = QPushButton(t("upd.dlg.later_btn"))
        self.later_btn.clicked.connect(self._on_later_or_cancel)
        btn_row.addWidget(self.later_btn)

        self.install_btn = QPushButton(t("upd.dlg.install_btn"))
        self.install_btn.setObjectName("GoldButton")
        self.install_btn.setDefault(True)
        self.install_btn.setEnabled(bool(info.asset_url))
        self.install_btn.clicked.connect(self._on_install_clicked)
        btn_row.addWidget(self.install_btn)
        root.addLayout(btn_row)

    def _on_install_clicked(self) -> None:
        self._downloading = True
        self.progress_wrap.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_lbl.setStyleSheet("color:#F3CA63;font-size:11px;background:transparent;")
        self.status_lbl.setText(t("upd.dlg.downloading_start"))
        self.install_btn.setEnabled(False)
        self.skip_btn.setEnabled(False)
        self.later_btn.setText(t("upd.dlg.cancel_btn"))
        self.install_requested.emit(self.info)

    def _on_later_or_cancel(self) -> None:
        if self._downloading:
            self.cancel_download_requested.emit()
            self.set_download_error(t("upd.dlg.cancelled"))
        else:
            self.reject()

    def _on_skip_clicked(self) -> None:
        self.skip_version_requested.emit(self.info.latest_version)
        self.reject()

    def set_progress(self, downloaded: int, total: int) -> None:
        self.progress_wrap.setVisible(True)
        if total > 0:
            pct = max(0, min(100, int(round(downloaded * 100 / total))))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.status_lbl.setText(
                t(
                    "upd.dlg.downloading_pct",
                    done=_fmt_size(downloaded),
                    total=_fmt_size(total),
                    pct=pct,
                )
            )
            if pct >= 100:
                self.status_lbl.setText(t("upd.dlg.verifying"))
        else:
            self.progress_bar.setRange(0, 0)
            self.status_lbl.setText(t("upd.dlg.downloading_unknown", done=_fmt_size(downloaded)))

    def set_status_message(self, message: str, color: str = "#6EE7A8") -> None:
        self.progress_wrap.setVisible(True)
        self.status_lbl.setStyleSheet(f"color:{color};font-size:11px;font-weight:600;background:transparent;")
        self.status_lbl.setText(message)

    def set_download_error(self, message: str) -> None:
        self._downloading = False
        self.progress_wrap.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_lbl.setStyleSheet("color:#F48B8B;font-size:11px;background:transparent;")
        self.status_lbl.setText(message)
        self.install_btn.setEnabled(bool(self.info.asset_url))
        self.skip_btn.setEnabled(True)
        self.later_btn.setText(t("upd.dlg.later_btn"))
