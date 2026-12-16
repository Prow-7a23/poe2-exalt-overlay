"""win_hook.py yapı boyutları ve kısayol ayrıştırma testleri."""

import ctypes

from poe2_exalt_overlay.win_hook import (
    HARDWAREINPUT,
    INPUT,
    KEYBDINPUT,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    MOUSEINPUT,
    is_poe2_title,
    parse_hotkey,
)


def test_win32_input_struct_sizes() -> None:
    is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
    if is_64bit:
        assert ctypes.sizeof(MOUSEINPUT) == 32
        assert ctypes.sizeof(KEYBDINPUT) == 24
        assert ctypes.sizeof(HARDWAREINPUT) == 8
        assert ctypes.sizeof(INPUT) == 40
    else:
        assert ctypes.sizeof(MOUSEINPUT) == 24
        assert ctypes.sizeof(KEYBDINPUT) == 16
        assert ctypes.sizeof(HARDWAREINPUT) == 8
        assert ctypes.sizeof(INPUT) == 28


def test_parse_hotkey_and_poe2_title() -> None:
    assert parse_hotkey("Ctrl+D") == (MOD_NOREPEAT | MOD_CONTROL, ord("D"))
    assert parse_hotkey("Ctrl+Alt+D") == (MOD_NOREPEAT | MOD_CONTROL | MOD_ALT, ord("D"))
    assert parse_hotkey("Ctrl+Shift+F4") == (MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, 0x73)
    assert parse_hotkey("") is None

    assert is_poe2_title("Path of Exile 2") is True
    assert is_poe2_title("Path of Exile 2 - DirectX 12") is True
    assert is_poe2_title("Notepad") is False
