"""Unit tests for poe2_exalt_overlay.font_guide."""

from __future__ import annotations

import codecs
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from poe2_exalt_overlay import font_guide as fg


class TestPresetsAndConstants:
    def test_constants(self) -> None:
        assert (
            fg.FONT_SUBSTITUTES_REG_PATH
            == r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontSubstitutes"
        )
        assert (
            fg.FONT_SUBSTITUTES_SUBKEY
            == r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\FontSubstitutes"
        )
        assert fg.POE2_FONT_KEYS == ("Fontin", "Fontin SmallCaps")

    def test_recommended_presets_structure(self) -> None:
        names = [preset.name for preset in fg.RECOMMENDED_POE2_FONTS]
        assert names == [
            "Bahnschrift",
            "Segoe UI",
            "Helvetica",
            "Arial",
            "Calibri",
            "Verdana",
            "Tahoma",
            "Consolas",
            "Inter",
            "Roboto",
        ]
        for preset in fg.RECOMMENDED_POE2_FONTS:
            assert isinstance(preset, fg.FontPreset)
            assert fg.sanitize_font_name(preset.name) == preset.name
            assert preset.badge in {"Windows", "Video", "Modern", "Mono"}
            assert preset.note_key.startswith("font.preset.")

        with pytest.raises(AttributeError):
            fg.RECOMMENDED_POE2_FONTS[0].name = "Other"  # type: ignore[misc]


class TestSanitizeFontName:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Segoe UI", "Segoe UI"),
            ("Bahnschrift", "Bahnschrift"),
            ("Helvetica Neue", "Helvetica Neue"),
            ("  Segoe   UI  ", "Segoe UI"),
            ("A" * 64, "A" * 64),
        ],
    )
    def test_valid_font_names(self, raw: str, expected: str) -> None:
        assert fg.sanitize_font_name(raw) == expected

    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "   ",
            "A" * 65,
            'Arial"',
            "Arial'",
            r"Arial\Bold",
            "Arial\nFontin=Comic Sans",
            "Arial\rBold",
            "Arial\tBold",
            "Arial\x00Bold",
            "Arial=Bold",
            "[HKEY_LOCAL_MACHINE]",
            "Arial]Bold",
        ],
    )
    def test_invalid_font_names_rejected(self, bad: str) -> None:
        with pytest.raises(ValueError):
            fg.sanitize_font_name(bad)


class TestRegContentBuilders:
    def test_build_apply_reg_content_exact_format_and_crlf(self) -> None:
        content = fg.build_apply_reg_content("  Bahnschrift  ")
        expected = (
            "Windows Registry Editor Version 5.00\r\n"
            "\r\n"
            "; PoE2 Exalt Overlay - Path of Exile 2 Custom Font (FontSubstitutes)\r\n"
            "; Restart Windows after applying for changes to take effect.\r\n"
            f"[{fg.FONT_SUBSTITUTES_REG_PATH}]\r\n"
            '"Fontin"="Bahnschrift"\r\n'
            '"Fontin SmallCaps"="Bahnschrift"\r\n'
        )
        assert content == expected
        assert "\n" not in content.replace("\r\n", "")

    def test_build_apply_reg_content_rejects_injection(self) -> None:
        with pytest.raises(ValueError):
            fg.build_apply_reg_content('Arial"\r\n"Evil"="1')

    def test_build_restore_reg_content_exact_format_and_crlf(self) -> None:
        content = fg.build_restore_reg_content()
        expected = (
            "Windows Registry Editor Version 5.00\r\n"
            "\r\n"
            "; PoE2 Exalt Overlay - Restore Path of Exile 2 Default Font (FontSubstitutes)\r\n"
            "; Restart Windows after applying for changes to take effect.\r\n"
            f"[{fg.FONT_SUBSTITUTES_REG_PATH}]\r\n"
            '"Fontin"=-\r\n'
            '"Fontin SmallCaps"=-\r\n'
        )
        assert content == expected
        assert "\n" not in content.replace("\r\n", "")


class TestWriteRegFile:
    def test_write_reg_file_utf16le_bom_and_roundtrip(self, tmp_path: Path) -> None:
        content = fg.build_apply_reg_content("Segoe UI")
        target = tmp_path / "nested" / "poe2_font.reg"

        written = fg.write_reg_file(target, content)
        assert written == target
        assert target.is_file()

        raw = target.read_bytes()
        assert raw.startswith(codecs.BOM_UTF16_LE)
        assert raw[:2] == b"\xff\xfe"

        decoded = raw.decode("utf-16")
        assert decoded == content
        assert "\n" not in decoded.replace("\r\n", "")

    def test_write_reg_file_normalizes_lf_to_crlf(self, tmp_path: Path) -> None:
        target = tmp_path / "lf.reg"
        fg.write_reg_file(target, "line1\nline2\n")
        decoded = target.read_bytes().decode("utf-16")
        assert decoded == "line1\r\nline2\r\n"


class TestSummarizeAndRegistry:
    def test_summarize_active_font(self) -> None:
        assert fg.summarize_active_font({}) == ""
        assert (
            fg.summarize_active_font(
                {"Fontin": "Bahnschrift", "Fontin SmallCaps": "Bahnschrift"}
            )
            == "Bahnschrift"
        )
        assert fg.summarize_active_font({"Fontin": "Segoe UI"}) == "Segoe UI"
        assert (
            fg.summarize_active_font({"Fontin SmallCaps": "Consolas"}) == "Consolas"
        )
        assert (
            fg.summarize_active_font(
                {"Fontin": "Arial", "Fontin SmallCaps": "Verdana"}
            )
            == "Arial / Verdana"
        )

    def test_read_current_font_substitutes_non_windows(self) -> None:
        if sys.platform != "win32":
            assert fg.read_current_font_substitutes() == {}

    def test_read_current_font_substitutes_windows_mock(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_winreg = types.SimpleNamespace(
            HKEY_LOCAL_MACHINE=0x80000002,
            KEY_READ=0x20019,
        )

        class _FakeKey:
            def __enter__(self) -> "_FakeKey":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

        values = {"Fontin": "Bahnschrift", "Fontin SmallCaps": 123}

        def _open_key(root: int, subkey: str, _res: int, _access: int) -> _FakeKey:
            assert root == fake_winreg.HKEY_LOCAL_MACHINE
            assert subkey == fg.FONT_SUBSTITUTES_SUBKEY
            return _FakeKey()

        def _query_value_ex(_key: _FakeKey, name: str) -> tuple[object, int]:
            if name not in values:
                raise FileNotFoundError(name)
            return (values[name], 1)

        fake_winreg.OpenKey = _open_key
        fake_winreg.QueryValueEx = _query_value_ex

        monkeypatch.setattr(fg.sys, "platform", "win32")
        monkeypatch.setitem(sys.modules, "winreg", fake_winreg)

        assert fg.read_current_font_substitutes() == {"Fontin": "Bahnschrift"}

    def test_apply_reg_file_via_uac_non_windows(self, tmp_path: Path) -> None:
        reg_file = fg.write_reg_file(
            tmp_path / "apply.reg", fg.build_apply_reg_content("Arial")
        )
        if sys.platform != "win32":
            assert fg.apply_reg_file_via_uac(reg_file) == (False, "not_windows")

    def test_apply_reg_file_via_uac_windows_mock(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(fg.sys, "platform", "win32")

        missing = tmp_path / "missing.reg"
        assert fg.apply_reg_file_via_uac(missing) == (False, "file_not_found")

        reg_file = fg.write_reg_file(
            tmp_path / "apply.reg", fg.build_apply_reg_content("Arial")
        )
        shell_execute = MagicMock(return_value=42)
        fake_windll = types.SimpleNamespace(
            shell32=types.SimpleNamespace(ShellExecuteW=shell_execute)
        )
        monkeypatch.setattr(fg.ctypes, "windll", fake_windll, raising=False)

        assert fg.apply_reg_file_via_uac(reg_file) == (True, "")
        shell_execute.assert_called_once_with(
            None,
            "runas",
            "regedit.exe",
            f'"{reg_file.resolve()}"',
            None,
            1,
        )

        shell_execute.return_value = 5
        assert fg.apply_reg_file_via_uac(reg_file) == (False, "shell_error:5")


def _get_qt_app():
    import os
    from PySide6.QtWidgets import QApplication
    from poe2_exalt_overlay.ui.theme import DARK_QSS

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if app.styleSheet() != DARK_QSS:
        app.setStyleSheet(DARK_QSS)
    return app


class TestFontGuideTabUI:
    def test_font_tab_presets_preview_compare_and_clipboard(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_exalt_overlay.i18n import get_language, set_language
        from poe2_exalt_overlay.ui.tabs.font_tab import FontGuideTabWidget

        _get_qt_app()
        prev_lang = get_language()
        try:
            set_language("en")
            tab = FontGuideTabWidget()
            assert tab.selected_font() == "Bahnschrift"
            assert '"Fontin"="Bahnschrift"' in tab.reg_preview_edit.toPlainText()
            assert "Bahnschrift" in tab.step3_lbl.text()

            # Switch preset to Helvetica
            tab._preset_cards["Helvetica"].click()
            assert tab.selected_font() == "Helvetica"
            assert tab._preset_cards["Helvetica"].isChecked()
            assert not tab._preset_cards["Bahnschrift"].isChecked()
            assert '"Fontin"="Helvetica"' in tab.reg_preview_edit.toPlainText()
            assert '"Fontin SmallCaps"="Helvetica"' in tab.reg_preview_edit.toPlainText()
            assert "Helvetica" in tab.step3_lbl.text()
            assert tab.selected_font_value_edit.text() == "Helvetica"
            assert tab.preview_item_name_lbl.font().family() == "Helvetica"

            # Switch back to Bahnschrift
            tab._preset_cards["Bahnschrift"].click()
            assert tab.selected_font() == "Bahnschrift"
            assert '"Fontin"="Bahnschrift"' in tab.reg_preview_edit.toPlainText()

            # Toggle compare card
            assert not tab.compare_card.isVisible()
            tab.compare_chk.setChecked(True)
            assert tab.compare_card.isVisibleTo(tab)
            assert "Fontin" in tab.compare_badge_lbl.text()

            # Clipboard copy buttons
            cb = QApplication.clipboard()
            tab.copy_path_btn.click()
            assert cb.text() == fg.FONT_SUBSTITUTES_REG_PATH
            tab.copy_fontin_btn.click()
            assert cb.text() == "Fontin"
            tab.copy_smallcaps_btn.click()
            assert cb.text() == "Fontin SmallCaps"
            tab.copy_font_btn.click()
            assert cb.text() == "Bahnschrift"

            # Invalid font name feedback
            tab.select_font('Bad"Font')
            tab.apply_uac_btn.click()
            assert tab.action_status_lbl.isVisibleTo(tab)
            assert "Invalid" in tab.action_status_lbl.text()

            tab.close()
        finally:
            set_language(prev_lang)

    def test_font_tab_retranslate_across_languages(self) -> None:
        from poe2_exalt_overlay.i18n import get_language, set_language, t
        from poe2_exalt_overlay.ui.tabs.font_tab import FontGuideTabWidget

        _get_qt_app()
        prev_lang = get_language()
        try:
            tab = FontGuideTabWidget()
            for lang in ("tr", "en", "zh"):
                set_language(lang)
                tab.retranslate_ui()
                assert tab.title_lbl.text() == t("font.title")
                assert tab.apply_uac_btn.text() == t("font.apply_uac_btn")
                assert tab.guide_title_lbl.text() == t("font.guide_title")
                assert tab.preview_tr_lbl.text() == t("font.preview_tr_sample")
                assert tab._preset_cards["Bahnschrift"].note_lbl.text() == t(
                    "font.preset.bahnschrift"
                )
            tab.close()
        finally:
            set_language(prev_lang)

    def test_dashboard_exposes_and_opens_font_tab(self) -> None:
        from poe2_exalt_overlay.config import AppConfig
        from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
        from poe2_exalt_overlay.ui.tabs.font_tab import FontGuideTabWidget

        _get_qt_app()
        dash = DashboardWindow(AppConfig())
        try:
            assert isinstance(dash.font_tab, FontGuideTabWidget)
            assert "font" in dash._tools_hist_btns

            dash.open_font_tab()
            assert dash.tabs.currentIndex() == 4
            assert dash._tools_hist_stack.currentWidget() is dash.font_tab
            assert dash._tools_hist_btns["font"].isChecked()

            # Verify shifted sibling tabs still map accurately
            dash.open_history_tab()
            assert dash._tools_hist_stack.currentWidget() is dash._hist_tab
            dash.open_test_tab()
            assert dash._tools_hist_stack.currentWidget() is dash._test_tab
        finally:
            dash.close()

