"""Windows global kısayol yakalama, Path of Exile 2 pencere kontrolü ve tekil kopyalama yardımcıları."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import time
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter

logger = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_SPECIAL_VKS: dict[str, int] = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}


# Win32 SendInput yapıları: 64-bit Windows'ta sizeof(INPUT) tam 40 byte,
# 32-bit'te 28 byte olmalıdır (LONG daima 32-bit işaretli tam sayıdır -> c_int32).
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_uint32),
        ("wParamL", ctypes.c_uint16),
        ("wParamH", ctypes.c_uint16),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("union", _INPUT_UNION),
    ]


FLASHW_STOP = 0x00000000
FLASHW_CAPTION = 0x00000001
FLASHW_TRAY = 0x00000002
FLASHW_ALL = FLASHW_CAPTION | FLASHW_TRAY  # 0x00000003
FLASHW_TIMER = 0x00000004
FLASHW_TIMERNOFG = 0x0000000C  # flash continuously until window comes to foreground


class FLASHWINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("hwnd", ctypes.c_void_p),
        ("dwFlags", ctypes.c_uint32),
        ("uCount", ctypes.c_uint32),
        ("dwTimeout", ctypes.c_uint32),
    ]


def parse_hotkey(hotkey: str) -> tuple[int, int] | None:
    """'Ctrl+Alt+D' gibi dizeleri Win32 (mods, vk) çiftine dönüştürür."""
    parts = [p.strip().upper() for p in hotkey.split("+") if p.strip()]
    if not parts:
        return None
    mods = MOD_NOREPEAT
    key_token = parts[-1]
    for mod in parts[:-1]:
        if mod in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif mod == "ALT":
            mods |= MOD_ALT
        elif mod == "SHIFT":
            mods |= MOD_SHIFT
        elif mod in ("WIN", "SUPER"):
            mods |= MOD_WIN

    if key_token in _SPECIAL_VKS:
        return mods, _SPECIAL_VKS[key_token]
    if len(key_token) == 1 and key_token.isalnum():
        return mods, ord(key_token)
    return None


def is_poe2_title(title: str) -> bool:
    t = title.strip().lower()
    return "path of exile 2" in t or "패스 오브 엑자일 2" in t


def is_running_as_admin() -> bool:
    """Windows에서 현재 프로세스가 관리자 권한(UAC 상승)으로 실행 중인지 확인합니다."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Windows UAC 프롬프트를 띄워 현재 앱을 관리자 권한으로 재실행합니다."""
    if not IS_WINDOWS:
        return False
    try:
        exe = sys.executable
        if getattr(sys, "frozen", False):
            args = [a for a in sys.argv[1:] if a != "--relaunch-admin"]
        else:
            args = [a for a in sys.argv if a != "--relaunch-admin"]
            if args and not os.path.isabs(args[0]) and os.path.exists(args[0]):
                args[0] = os.path.abspath(args[0])
        args.append("--relaunch-admin")
        params = subprocess.list2cmdline(args)
        cwd = os.getcwd()
        ret = int(ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, cwd, 1))
        return ret > 32
    except Exception as exc:
        logger.warning("Failed to relaunch as admin: %s", exc)
        return False


if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    MAPVK_VK_TO_VSC = 0
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_SHIFT = 0x10
    VK_LSHIFT = 0xA0
    VK_RSHIFT = 0xA1
    VK_LCONTROL = 0xA2
    VK_RCONTROL = 0xA3
    VK_LMENU = 0xA4
    VK_RMENU = 0xA5
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C
    VK_C = 0x43
    SW_RESTORE = 9

    HWND_TOPMOST = wintypes.HWND(-1)
    HWND_NOTOPMOST = wintypes.HWND(-2)
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040

    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.GetClipboardSequenceNumber.argtypes = []
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.FlashWindowEx.argtypes = [ctypes.POINTER(FLASHWINFO)]
    user32.FlashWindowEx.restype = wintypes.BOOL

    def _key_input(vk: int, key_up: bool = False) -> INPUT:
        flags = KEYEVENTF_KEYUP if key_up else 0
        scan = int(user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC))
        return INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
            ),
        )

    def _send_inputs(inputs: list[INPUT]) -> int:
        if not inputs:
            return 0
        arr = (INPUT * len(inputs))(*inputs)
        sent = int(user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)))
        if sent == 0:
            err = ctypes.get_last_error()
            logger.warning(
                "SendInput returned 0 (winerr=%s); PoE 2 may be running as administrator (UIPI block).",
                err,
            )
        return sent

    def get_foreground_window_info() -> tuple[int, str]:
        hwnd = int(user32.GetForegroundWindow() or 0)
        if not hwnd:
            return 0, ""
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        return hwnd, buf.value

    def find_poe2_hwnd() -> int:
        found = 0

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            nonlocal found
            if not user32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if is_poe2_title(buf.value):
                found = int(hwnd)
                return False
            return True

        user32.EnumWindows(_enum_cb, 0)
        return found

    def get_cursor_pos() -> tuple[int, int] | None:
        pt = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
        return None

    def set_window_topmost(hwnd: int, topmost: bool) -> None:
        if not hwnd:
            return
        try:
            insert_after = HWND_TOPMOST if topmost else HWND_NOTOPMOST
            user32.SetWindowPos(
                int(hwnd),
                insert_after,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    def bring_window_to_front(hwnd: int, topmost: bool = True) -> None:
        if not hwnd:
            return
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        fg_tid = int(user32.GetWindowThreadProcessId(fg_hwnd, None) or 0) if fg_hwnd else 0
        cur_tid = int(kernel32.GetCurrentThreadId() or 0)
        attached = False
        try:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            if topmost:
                user32.SetWindowPos(
                    int(hwnd),
                    HWND_TOPMOST,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
                )
            if fg_tid and cur_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
            user32.BringWindowToTop(int(hwnd))
            user32.SetForegroundWindow(int(hwnd))
        except Exception:
            pass
        finally:
            if attached:
                try:
                    user32.AttachThreadInput(fg_tid, cur_tid, False)
                except Exception:
                    pass

    def restore_window_focus(hwnd: int) -> None:
        if not hwnd:
            return
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        fg_tid = int(user32.GetWindowThreadProcessId(fg_hwnd, None) or 0) if fg_hwnd else 0
        cur_tid = int(kernel32.GetCurrentThreadId() or 0)
        attached = False
        try:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            if fg_tid and cur_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
            user32.BringWindowToTop(int(hwnd))
            user32.SetForegroundWindow(int(hwnd))
        except Exception:
            pass
        finally:
            if attached:
                try:
                    user32.AttachThreadInput(fg_tid, cur_tid, False)
                except Exception:
                    pass

    def flash_window_taskbar(
        hwnd: int,
        *,
        start: bool = True,
        stop: bool = False,
        count: int = 0,
        until_focus: bool = True,
    ) -> bool:
        try:
            h = int(hwnd)
        except (TypeError, ValueError):
            return False
        if h <= 0:
            return False
        active = bool(start) and not bool(stop)
        if active:
            flags = FLASHW_ALL | (
                FLASHW_TIMERNOFG if until_focus else (FLASHW_TIMER if count == 0 else 0)
            )
            u_count = max(0, int(count))
        else:
            flags = FLASHW_STOP
            u_count = 0
        info = FLASHWINFO(
            cbSize=ctypes.sizeof(FLASHWINFO),
            hwnd=ctypes.c_void_p(h),
            dwFlags=flags,
            uCount=u_count,
            dwTimeout=0,
        )
        try:
            user32.FlashWindowEx(ctypes.byref(info))
            return True
        except Exception:
            return False

    def trigger_poe2_copy(
        overlay_hwnds: set[int] | None = None,
        trigger_vk: int | None = None,
    ) -> tuple[bool, int, tuple[int, int] | None]:
        """
        GGG kurallarına uygun olarak (1 kısayol = 1 kopyalama eylemi) Path of Exile 2
        ön plandaysa tekil Ctrl+Alt+C gönderir ve pano değişimini bekler.
        Dönüş: (kopyalama_gönderildi_mi, hedef_pencere_hwnd, imleç_koordinatı)
        """
        fg_hwnd, fg_title = get_foreground_window_info()
        cursor = get_cursor_pos()

        if overlay_hwnds and fg_hwnd in overlay_hwnds:
            poe_hwnd = find_poe2_hwnd()
            if poe_hwnd:
                restore_window_focus(poe_hwnd)
                time.sleep(0.05)
                fg_hwnd, fg_title = get_foreground_window_info()

        if not is_poe2_title(fg_title):
            return False, fg_hwnd, cursor

        # Kullanıcının basılı tuttuğu modifier ve tetikleyici tuşlarını bırak
        release_candidates = [
            VK_LCONTROL, VK_RCONTROL, VK_CONTROL,
            VK_LMENU, VK_RMENU, VK_MENU,
            VK_LSHIFT, VK_RSHIFT, VK_SHIFT,
            VK_LWIN, VK_RWIN,
        ]
        if trigger_vk:
            release_candidates.append(trigger_vk)

        release_seq: list[INPUT] = []
        for mod_vk in release_candidates:
            if user32.GetAsyncKeyState(mod_vk) & 0x8000:
                release_seq.append(_key_input(mod_vk, key_up=True))
        if release_seq:
            _send_inputs(release_seq)
            time.sleep(0.03)

        seq_before = int(user32.GetClipboardSequenceNumber())

        # Önce gelişmiş kopyalama: Ctrl+Alt+C (bas-bekle-bırak ile RawInput uyumu)
        _send_inputs([
            _key_input(VK_CONTROL, key_up=False),
            _key_input(VK_MENU, key_up=False),
            _key_input(VK_C, key_up=False),
        ])
        time.sleep(0.025)
        _send_inputs([
            _key_input(VK_C, key_up=True),
            _key_input(VK_MENU, key_up=True),
            _key_input(VK_CONTROL, key_up=True),
        ])

        deadline = time.monotonic() + 0.25
        changed = False
        while time.monotonic() < deadline:
            if int(user32.GetClipboardSequenceNumber()) != seq_before:
                changed = True
                break
            time.sleep(0.015)

        if not changed:
            # Standart Ctrl+C dene
            _send_inputs([
                _key_input(VK_CONTROL, key_up=False),
                _key_input(VK_C, key_up=False),
            ])
            time.sleep(0.025)
            _send_inputs([
                _key_input(VK_C, key_up=True),
                _key_input(VK_CONTROL, key_up=True),
            ])
            deadline2 = time.monotonic() + 0.20
            while time.monotonic() < deadline2:
                if int(user32.GetClipboardSequenceNumber()) != seq_before:
                    changed = True
                    break
                time.sleep(0.015)

        if changed:
            time.sleep(0.02)
        return changed, fg_hwnd, cursor

    VK_RETURN = 0x0D
    VK_A = 0x41
    VK_V = 0x56
    VK_U = 0x55

    def _release_modifiers() -> None:
        mods = [
            VK_LCONTROL, VK_RCONTROL, VK_CONTROL,
            VK_LMENU, VK_RMENU, VK_MENU,
            VK_LSHIFT, VK_RSHIFT, VK_SHIFT,
            VK_LWIN, VK_RWIN,
        ]
        seq = [_key_input(vk, key_up=True) for vk in mods if user32.GetAsyncKeyState(vk) & 0x8000]
        if seq:
            _send_inputs(seq)
            time.sleep(0.025)

    def _ensure_poe2_foreground(overlay_hwnds: set[int] | None = None) -> bool:
        fg_hwnd, fg_title = get_foreground_window_info()
        if overlay_hwnds and fg_hwnd in overlay_hwnds:
            poe_hwnd = find_poe2_hwnd()
            if poe_hwnd:
                restore_window_focus(poe_hwnd)
                time.sleep(0.05)
                fg_hwnd, fg_title = get_foreground_window_info()
        return is_poe2_title(fg_title)

    def send_poe2_chat_command(
        command: str,
        overlay_hwnds: set[int] | None = None,
        get_clipboard: Callable[[], str] | None = None,
        set_clipboard: Callable[[str], None] | None = None,
    ) -> bool:
        """GGG kurallarına uygun olarak (1 tuş = 1 sohbet komutu) panodan yapıştırarak sohbet komutu gönderir.

        Türkçe Q dahil tüm klavye düzenlerinde '/' karakteri sorunsuz gönderilir.
        """
        cmd = command.strip()
        if not cmd or not _ensure_poe2_foreground(overlay_hwnds):
            return False
        if get_clipboard is None or set_clipboard is None:
            return False

        _release_modifiers()
        prev_clip = ""
        try:
            prev_clip = get_clipboard()
        except Exception:
            prev_clip = ""
        if not isinstance(prev_clip, str):
            prev_clip = ""

        clip_overwritten = False
        try:
            set_clipboard(cmd)
            clip_overwritten = True
            time.sleep(0.03)
            # Enter (sohbeti aç) -> Ctrl+A (önceki #/@ önekini seç) -> Ctrl+V (yapıştır) -> Enter (gönder)
            _send_inputs([_key_input(VK_RETURN, False), _key_input(VK_RETURN, True)])
            time.sleep(0.045)
            _send_inputs([
                _key_input(VK_CONTROL, False),
                _key_input(VK_A, False),
                _key_input(VK_A, True),
                _key_input(VK_CONTROL, True),
            ])
            time.sleep(0.025)
            _send_inputs([
                _key_input(VK_CONTROL, False),
                _key_input(VK_V, False),
                _key_input(VK_V, True),
                _key_input(VK_CONTROL, True),
            ])
            time.sleep(0.03)
            _send_inputs([_key_input(VK_RETURN, False), _key_input(VK_RETURN, True)])
            time.sleep(0.12)
            return True
        except Exception:
            return False
        finally:
            # Yalnızca boş olmayan metin panosunu geri yükle; görsel/dosya panosunu silme.
            if clip_overwritten and prev_clip:
                try:
                    set_clipboard(prev_clip)
                except Exception:
                    pass

    def send_poe2_key(vk: int, overlay_hwnds: set[int] | None = None) -> bool:
        """Path of Exile 2 ön plandayken tekil bir tuş basımı gönderir (ör. U -> Dünya Haritası)."""
        if not _ensure_poe2_foreground(overlay_hwnds):
            return False
        _release_modifiers()
        _send_inputs([_key_input(vk, False)])
        time.sleep(0.025)
        _send_inputs([_key_input(vk, True)])
        return True

else:
    VK_U = 0x55

    def get_foreground_window_info() -> tuple[int, str]:
        return 0, ""

    def find_poe2_hwnd() -> int:
        return 0

    def get_cursor_pos() -> tuple[int, int] | None:
        return None

    def set_window_topmost(hwnd: int, topmost: bool) -> None:
        return None

    def bring_window_to_front(hwnd: int, topmost: bool = True) -> None:
        return None

    def restore_window_focus(hwnd: int) -> None:
        return None

    def flash_window_taskbar(
        hwnd: int,
        *,
        start: bool = True,
        stop: bool = False,
        count: int = 0,
        until_focus: bool = True,
    ) -> bool:
        return False

    def trigger_poe2_copy(
        overlay_hwnds: set[int] | None = None,
        trigger_vk: int | None = None,
    ) -> tuple[bool, int, tuple[int, int] | None]:
        return False, 0, None

    def send_poe2_chat_command(
        command: str,
        overlay_hwnds: set[int] | None = None,
        get_clipboard: Callable[[], str] | None = None,
        set_clipboard: Callable[[str], None] | None = None,
    ) -> bool:
        return False

    def send_poe2_key(vk: int, overlay_hwnds: set[int] | None = None) -> bool:
        return False


MAX_QUICK_REPLY_LEN = 250


def send_quick_reply_preset(
    text: str,
    overlay_hwnds: set[int] | None = None,
    get_clipboard: Callable[[], str] | None = None,
    set_clipboard: Callable[[str], None] | None = None,
) -> bool:
    """Strictly 1 explicit action -> 1 PoE 2 chat paste via send_poe2_chat_command.

    Rejects empty/whitespace strings, strips newlines/control line breaks, and
    enforces ``len(cleaned) <= 250``.
    """
    if not isinstance(text, str):
        return False
    cleaned = " ".join(part.strip() for part in text.splitlines() if part.strip())
    if not cleaned or len(cleaned) > MAX_QUICK_REPLY_LEN:
        return False
    return send_poe2_chat_command(
        cleaned,
        overlay_hwnds=overlay_hwnds,
        get_clipboard=get_clipboard,
        set_clipboard=set_clipboard,
    )


class Win32HotkeyFilter(QAbstractNativeEventFilter):
    """Qt uygulama olay döngüsünde Windows WM_HOTKEY mesajlarını dinler."""

    def __init__(self, on_hotkey: Callable[[int], None]) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey
        self._registered: list[tuple[int, int]] = []

    def register_all(self, bindings: dict[int, str], hwnd: int | None = None) -> dict[int, bool]:
        results: dict[int, bool] = {}
        self.unregister_all()
        if not IS_WINDOWS:
            return {hid: False for hid in bindings}
        target_hwnd = int(hwnd) if hwnd else 0
        for hid, hk_str in bindings.items():
            parsed = parse_hotkey(hk_str)
            if not parsed:
                results[hid] = False
                continue
            mods, vk = parsed
            ok = bool(user32.RegisterHotKey(target_hwnd or None, hid, mods, vk))
            results[hid] = ok
            if ok:
                self._registered.append((hid, target_hwnd))
        return results

    def unregister_all(self) -> None:
        if not IS_WINDOWS:
            self._registered.clear()
            return
        for hid, target_hwnd in self._registered:
            try:
                user32.UnregisterHotKey(target_hwnd or None, hid)
            except Exception:
                pass
        self._registered.clear()

    def nativeEventFilter(self, eventType, message):  # type: ignore[override]
        if not IS_WINDOWS:
            return False, 0
        try:
            etype = bytes(eventType).decode("ascii", errors="ignore")
            if etype in ("windows_generic_MSG", "windows_dispatcher_MSG"):
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._on_hotkey(int(msg.wParam))
                    return True, 0
        except Exception:
            pass
        return False, 0
