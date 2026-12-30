"""win_hook.py yapı boyutları ve kısayol ayrıştırma testleri."""

import ctypes
import inspect

from poe2_exalt_overlay.win_hook import (
    FLASHWINFO,
    HARDWAREINPUT,
    INPUT,
    IS_WINDOWS,
    KEYBDINPUT,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    MOUSEINPUT,
    bring_window_to_front,
    find_poe2_hwnd,
    flash_window_taskbar,
    get_foreground_window_info,
    is_poe2_title,
    parse_hotkey,
    restore_window_focus,
    set_window_topmost,
)


def test_win32_input_struct_sizes() -> None:
    is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
    if is_64bit:
        assert ctypes.sizeof(MOUSEINPUT) == 32
        assert ctypes.sizeof(KEYBDINPUT) == 24
        assert ctypes.sizeof(HARDWAREINPUT) == 8
        assert ctypes.sizeof(INPUT) == 40
        assert ctypes.sizeof(FLASHWINFO) == 32
    else:
        assert ctypes.sizeof(MOUSEINPUT) == 24
        assert ctypes.sizeof(KEYBDINPUT) == 16
        assert ctypes.sizeof(HARDWAREINPUT) == 8
        assert ctypes.sizeof(INPUT) == 28
        assert ctypes.sizeof(FLASHWINFO) == 20


def test_parse_hotkey_and_poe2_title() -> None:
    assert parse_hotkey("Ctrl+D") == (MOD_NOREPEAT | MOD_CONTROL, ord("D"))
    assert parse_hotkey("Ctrl+Alt+D") == (MOD_NOREPEAT | MOD_CONTROL | MOD_ALT, ord("D"))
    assert parse_hotkey("Ctrl+Shift+F4") == (MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, 0x73)
    assert parse_hotkey("F9") == (MOD_NOREPEAT, 0x78)
    assert parse_hotkey("") is None

    assert is_poe2_title("Path of Exile 2") is True
    assert is_poe2_title("Path of Exile 2 - DirectX 12") is True
    assert is_poe2_title("패스 오브 엑자일 2") is True
    assert is_poe2_title("Notepad") is False

    # HWND=0 / Linux no-op safety checks
    set_window_topmost(0, True)
    bring_window_to_front(0, True)
    restore_window_focus(0)
    assert flash_window_taskbar(0) is False
    fg_hwnd, fg_title = get_foreground_window_info()
    assert isinstance(fg_hwnd, int) and isinstance(fg_title, str)
    poe_hwnd = find_poe2_hwnd()
    assert isinstance(poe_hwnd, int)
    if not IS_WINDOWS:
        assert (fg_hwnd, fg_title) == (0, "")
        assert poe_hwnd == 0
        assert flash_window_taskbar(12345) is False
        assert flash_window_taskbar(12345, start=False) is False
        assert flash_window_taskbar(12345, stop=True) is False
        assert flash_window_taskbar(12345, count=0, until_focus=True) is False


def test_focus_helpers_do_not_use_attach_thread_input() -> None:
    restore_window_focus(0)
    bring_window_to_front(0, False)
    if IS_WINDOWS:
        assert "AttachThreadInput" not in inspect.getsource(bring_window_to_front)
        assert "AttachThreadInput" not in inspect.getsource(restore_window_focus)
