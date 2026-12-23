//! Native Win32 hotkeys, foreground checks, SendInput, clipboard, overlay styles, and audio.
//!
//! Uses focus-gated `RegisterHotKey` + `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)` exclusively.
//! Never installs `WH_KEYBOARD_LL` hooks.

use crate::chat::{format_hideout_command, sanitize_chat_message};
use crate::error::{Result, WinError};
use crate::geometry::Rect;
use crate::hotkey::{HotkeyBinding, HotkeyId, VK_U};
use crate::window_match::{focus_hotkeys_should_be_active, is_poe2_window, ForegroundWindowInfo};
use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::ffi::c_void;
use std::path::Path;
use std::sync::mpsc::{self, Sender};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Duration;
use tracing::{debug, warn};
use windows::core::{w, PCWSTR, PWSTR};
use windows::Win32::Foundation::{
    CloseHandle, GetLastError, GlobalFree, BOOL, ERROR_ALREADY_EXISTS, HANDLE, HGLOBAL, HMODULE,
    HWND, LPARAM, POINT, RECT, WPARAM,
};
use windows::Win32::Graphics::Dwm::{
    DwmSetWindowAttribute, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE, DWMWA_WINDOW_CORNER_PREFERENCE,
    DWMWCP_DONOTROUND, DWM_WINDOW_CORNER_PREFERENCE,
};
use windows::Win32::Media::Audio::{PlaySoundW, SND_ALIAS, SND_ASYNC, SND_FILENAME, SND_NODEFAULT};
use windows::Win32::Security::{GetTokenInformation, TokenElevation, TOKEN_ELEVATION, TOKEN_QUERY};
use windows::Win32::System::DataExchange::{
    CloseClipboard, EmptyClipboard, GetClipboardData, GetClipboardSequenceNumber,
    IsClipboardFormatAvailable, OpenClipboard, SetClipboardData,
};
use windows::Win32::System::Memory::{
    GlobalAlloc, GlobalLock, GlobalSize, GlobalUnlock, GMEM_MOVEABLE,
};
use windows::Win32::System::Threading::{
    AttachThreadInput, CreateMutexW, GetCurrentProcess, GetCurrentThreadId, OpenProcess,
    OpenProcessToken, QueryFullProcessImageNameW, PROCESS_NAME_WIN32,
    PROCESS_QUERY_LIMITED_INFORMATION,
};
use windows::Win32::UI::Accessibility::{SetWinEventHook, UnhookWinEvent, HWINEVENTHOOK};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, MapVirtualKeyW, RegisterHotKey, SendInput, UnregisterHotKey,
    HOT_KEY_MODIFIERS, INPUT, INPUT_0, INPUT_KEYBOARD, KEYBDINPUT, KEYBD_EVENT_FLAGS,
    KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE, MAPVK_VK_TO_VSC, VIRTUAL_KEY, VK_A,
    VK_C, VK_CONTROL, VK_LBUTTON, VK_LCONTROL, VK_LMENU, VK_LSHIFT, VK_LWIN, VK_MENU, VK_RCONTROL,
    VK_RETURN, VK_RMENU, VK_RSHIFT, VK_RWIN, VK_SHIFT, VK_V,
};
use windows::Win32::UI::WindowsAndMessaging::{
    BringWindowToTop, EnumWindows, GetClassNameW, GetCursorPos, GetForegroundWindow, GetMessageW,
    GetWindowLongW, GetWindowRect, GetWindowTextW, GetWindowThreadProcessId, IsIconic,
    IsWindowVisible, PeekMessageW, PostThreadMessageW, SetForegroundWindow, SetWindowLongW,
    SetWindowPos, ShowWindow, EVENT_SYSTEM_FOREGROUND, GWL_EXSTYLE, HWND_NOTOPMOST, HWND_TOP,
    HWND_TOPMOST, MSG, PM_NOREMOVE, SWP_ASYNCWINDOWPOS, SWP_FRAMECHANGED, SWP_NOACTIVATE,
    SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SWP_SHOWWINDOW, SW_RESTORE, SW_SHOW, SW_SHOWNA,
    WINEVENT_OUTOFCONTEXT, WM_APP, WM_HOTKEY, WM_QUIT, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST, WS_EX_TRANSPARENT,
};

const CF_UNICODETEXT_FMT: u32 = 13;
const CLIPBOARD_RETRIES: usize = 5;
const CLIPBOARD_RETRY_DELAY: Duration = Duration::from_millis(10);
const WM_APP_REFRESH: u32 = WM_APP + 1;
const WM_APP_FOCUS_CHANGED: u32 = WM_APP + 2;
const E_INVALIDARG_HRESULT: i32 = 0x8007_0057_u32 as i32;

struct OwnedHandle(HANDLE);

impl Drop for OwnedHandle {
    fn drop(&mut self) {
        if !self.0.is_invalid() && !self.0 .0.is_null() {
            unsafe {
                let _ = CloseHandle(self.0);
            }
        }
    }
}

struct ClipboardLock;

impl ClipboardLock {
    fn acquire() -> Result<Self> {
        for attempt in 0..CLIPBOARD_RETRIES {
            let res = unsafe { OpenClipboard(HWND::default()) };
            if res.is_ok() {
                return Ok(Self);
            }
            if attempt + 1 < CLIPBOARD_RETRIES {
                thread::sleep(CLIPBOARD_RETRY_DELAY);
            }
        }
        Err(WinError::ClipboardBusy)
    }
}

impl Drop for ClipboardLock {
    fn drop(&mut self) {
        unsafe {
            let _ = CloseClipboard();
        }
    }
}

#[derive(Debug)]
struct SharedHotkeyConfig {
    bindings: Vec<HotkeyBinding>,
    allowlisted_hwnds: HashSet<isize>,
}

#[derive(Default)]
struct HookThreadState {
    thread_id: u32,
    registered: HashMap<HotkeyId, (u32, u32)>,
}

thread_local! {
    static HOOK_THREAD_STATE: RefCell<HookThreadState> = RefCell::new(HookThreadState::default());
}

unsafe extern "system" fn win_event_proc(
    _hook: HWINEVENTHOOK,
    event: u32,
    _hwnd: HWND,
    _id_object: i32,
    _id_child: i32,
    _event_thread: u32,
    _event_time: u32,
) {
    if event != EVENT_SYSTEM_FOREGROUND {
        return;
    }
    HOOK_THREAD_STATE.with(|cell| {
        let tid = cell.borrow().thread_id;
        if tid != 0 {
            let _ = PostThreadMessageW(tid, WM_APP_FOCUS_CHANGED, WPARAM(0), LPARAM(0));
        }
    });
}

fn snapshot_config(
    shared: &Arc<Mutex<SharedHotkeyConfig>>,
) -> (Vec<HotkeyBinding>, HashSet<isize>) {
    match shared.lock() {
        Ok(guard) => (guard.bindings.clone(), guard.allowlisted_hwnds.clone()),
        Err(poisoned) => {
            let guard = poisoned.into_inner();
            (guard.bindings.clone(), guard.allowlisted_hwnds.clone())
        }
    }
}

fn register_binding(binding: HotkeyBinding) -> bool {
    let res = unsafe {
        RegisterHotKey(
            HWND::default(),
            binding.id.as_id(),
            HOT_KEY_MODIFIERS(binding.raw_modifiers()),
            binding.vk,
        )
    };
    if let Err(err) = res {
        warn!(
            hotkey = ?binding.id,
            mods = format_args!("{:#x}", binding.raw_modifiers()),
            vk = format_args!("{:#x}", binding.vk),
            code = format_args!("{:#010x}", err.code().0 as u32),
            "RegisterHotKey failed"
        );
        false
    } else {
        true
    }
}

fn unregister_id(id: HotkeyId) {
    unsafe {
        if let Err(err) = UnregisterHotKey(HWND::default(), id.as_id()) {
            debug!(
                hotkey = ?id,
                code = format_args!("{:#010x}", err.code().0 as u32),
                "UnregisterHotKey failed"
            );
        }
    }
}

fn sync_hotkeys(shared: &Arc<Mutex<SharedHotkeyConfig>>) {
    let (bindings, allowlisted) = snapshot_config(shared);
    let fg = get_foreground_window_info();
    let focus_active = focus_hotkeys_should_be_active(fg.hwnd, fg.is_poe2, &allowlisted);

    let mut desired: HashMap<HotkeyId, HotkeyBinding> = HashMap::new();
    for b in bindings {
        if b.id.is_global() || focus_active {
            desired.insert(b.id, b);
        }
    }

    HOOK_THREAD_STATE.with(|cell| {
        let mut state = cell.borrow_mut();

        let to_remove: Vec<HotkeyId> = state
            .registered
            .iter()
            .filter_map(|(&id, &(mods, vk))| match desired.get(&id) {
                Some(b) if b.raw_modifiers() == mods && b.vk == vk => None,
                _ => Some(id),
            })
            .collect();

        for id in to_remove {
            unregister_id(id);
            state.registered.remove(&id);
        }

        for (id, binding) in desired {
            if state.registered.contains_key(&id) {
                continue;
            }
            if register_binding(binding) {
                state
                    .registered
                    .insert(id, (binding.raw_modifiers(), binding.vk));
            }
        }
    });

    // Re-assert topmost Z-order asynchronously when PoE 2 takes focus so borderless game windows
    // cannot bury visible topmost overlays (ingame-dock, price-overlay, dashboard in overlay mode).
    if fg.is_poe2 {
        for raw in allowlisted {
            if raw == 0 {
                continue;
            }
            let h = HWND(raw as *mut c_void);
            unsafe {
                if !IsWindowVisible(h).as_bool() {
                    continue;
                }
                let ex = GetWindowLongW(h, GWL_EXSTYLE) as u32;
                if (ex & WS_EX_TOPMOST.0) != 0 {
                    let _ = SetWindowPos(
                        h,
                        HWND_TOPMOST,
                        0,
                        0,
                        0,
                        0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS,
                    );
                }
            }
        }
    }
}

fn unregister_all_thread_hotkeys() {
    HOOK_THREAD_STATE.with(|cell| {
        let mut state = cell.borrow_mut();
        for id in state.registered.keys().copied().collect::<Vec<_>>() {
            unregister_id(id);
        }
        state.registered.clear();
        state.thread_id = 0;
    });
}

/// Dedicated message-pump manager using focus-gated `RegisterHotKey` + `SetWinEventHook`.
#[derive(Debug)]
pub struct HotkeyManager {
    shared: Arc<Mutex<SharedHotkeyConfig>>,
    thread_id: u32,
    join_handle: Option<JoinHandle<()>>,
}

impl HotkeyManager {
    /// Spawn the hotkey message-pump thread and install `EVENT_SYSTEM_FOREGROUND` gating.
    pub fn start(
        bindings: Vec<HotkeyBinding>,
        allowlisted_hwnds: Vec<isize>,
        tx: Sender<HotkeyId>,
    ) -> Result<Self> {
        let allow_set: HashSet<isize> = allowlisted_hwnds.into_iter().filter(|&h| h != 0).collect();
        let shared = Arc::new(Mutex::new(SharedHotkeyConfig {
            bindings,
            allowlisted_hwnds: allow_set,
        }));
        let shared_thread = Arc::clone(&shared);
        let (ready_tx, ready_rx) = mpsc::sync_channel::<Result<u32>>(1);

        let join_handle = thread::Builder::new()
            .name("poe2-hotkey-pump".into())
            .spawn(move || {
                let tid = unsafe { GetCurrentThreadId() };

                // Force creation of the thread message queue before publishing `tid`.
                let mut init_msg = MSG::default();
                unsafe {
                    let _ = PeekMessageW(&mut init_msg, HWND::default(), 0, 0, PM_NOREMOVE);
                }

                let hook = unsafe {
                    SetWinEventHook(
                        EVENT_SYSTEM_FOREGROUND,
                        EVENT_SYSTEM_FOREGROUND,
                        HMODULE::default(),
                        Some(win_event_proc),
                        0,
                        0,
                        WINEVENT_OUTOFCONTEXT,
                    )
                };
                if hook.0.is_null() {
                    let code = unsafe { GetLastError().0 };
                    let _ = ready_tx.send(Err(WinError::Api {
                        api: "SetWinEventHook",
                        code,
                    }));
                    return;
                }

                HOOK_THREAD_STATE.with(|cell| {
                    cell.borrow_mut().thread_id = tid;
                });

                sync_hotkeys(&shared_thread);
                let _ = ready_tx.send(Ok(tid));

                let mut msg = MSG::default();
                loop {
                    let status = unsafe { GetMessageW(&mut msg, HWND::default(), 0, 0) }.0;
                    if status <= 0 {
                        break;
                    }
                    match msg.message {
                        WM_HOTKEY => {
                            if let Some(id) = HotkeyId::from_id(msg.wParam.0 as i32) {
                                if tx.send(id).is_err() {
                                    break;
                                }
                            }
                        }
                        WM_APP_REFRESH | WM_APP_FOCUS_CHANGED => {
                            sync_hotkeys(&shared_thread);
                        }
                        _ => {}
                    }
                }

                unregister_all_thread_hotkeys();
                unsafe {
                    let _ = UnhookWinEvent(hook);
                }
            })
            .map_err(|e| WinError::HotkeyThread(e.to_string()))?;

        match ready_rx.recv() {
            Ok(Ok(thread_id)) => Ok(Self {
                shared,
                thread_id,
                join_handle: Some(join_handle),
            }),
            Ok(Err(err)) => {
                let _ = join_handle.join();
                Err(err)
            }
            Err(_) => {
                let _ = join_handle.join();
                Err(WinError::HotkeyThread(
                    "message-pump thread exited before startup completed".into(),
                ))
            }
        }
    }

    /// Update overlay HWNDs permitted to keep focus-gated hotkeys active.
    pub fn set_allowlisted_hwnds(&self, hwnds: Vec<isize>) -> Result<()> {
        {
            let mut guard = self
                .shared
                .lock()
                .map_err(|_| WinError::HotkeyThread("allowlist lock poisoned".into()))?;
            guard.allowlisted_hwnds = hwnds.into_iter().filter(|&h| h != 0).collect();
        }
        self.post_refresh()
    }

    /// Replace active hotkey bindings and synchronize registrations on the pump thread.
    pub fn update_bindings(&self, bindings: Vec<HotkeyBinding>) -> Result<()> {
        {
            let mut guard = self
                .shared
                .lock()
                .map_err(|_| WinError::HotkeyThread("bindings lock poisoned".into()))?;
            guard.bindings = bindings;
        }
        self.post_refresh()
    }

    fn post_refresh(&self) -> Result<()> {
        if self.thread_id == 0 {
            return Ok(());
        }
        unsafe {
            PostThreadMessageW(self.thread_id, WM_APP_REFRESH, WPARAM(0), LPARAM(0)).map_err(|e| {
                WinError::Api {
                    api: "PostThreadMessageW",
                    code: e.code().0 as u32,
                }
            })
        }
    }

    /// Gracefully stop the message-pump thread via `WM_QUIT` and join it.
    pub fn stop(&mut self) {
        if self.thread_id != 0 {
            unsafe {
                let _ = PostThreadMessageW(self.thread_id, WM_QUIT, WPARAM(0), LPARAM(0));
            }
            self.thread_id = 0;
        }
        if let Some(handle) = self.join_handle.take() {
            let _ = handle.join();
        }
    }
}

impl Drop for HotkeyManager {
    fn drop(&mut self) {
        self.stop();
    }
}

fn hwnd_from_isize(hwnd: isize) -> Result<HWND> {
    if hwnd == 0 {
        return Err(WinError::InvalidWindowHandle);
    }
    Ok(HWND(hwnd as *mut c_void))
}

fn read_window_class(hwnd: HWND) -> String {
    let mut buf = [0u16; 256];
    let len = unsafe { GetClassNameW(hwnd, &mut buf) };
    if len <= 0 {
        return String::new();
    }
    String::from_utf16_lossy(&buf[..len as usize])
}

fn read_window_text(hwnd: HWND) -> String {
    let mut buf = [0u16; 512];
    let len = unsafe { GetWindowTextW(hwnd, &mut buf) };
    if len <= 0 {
        return String::new();
    }
    String::from_utf16_lossy(&buf[..len as usize])
}

fn is_token_elevated(token: HANDLE) -> bool {
    let mut elevation = TOKEN_ELEVATION::default();
    let mut return_len: u32 = 0;
    let ok = unsafe {
        GetTokenInformation(
            token,
            TokenElevation,
            Some((&mut elevation as *mut TOKEN_ELEVATION).cast::<c_void>()),
            std::mem::size_of::<TOKEN_ELEVATION>() as u32,
            &mut return_len,
        )
    };
    ok.is_ok() && elevation.TokenIsElevated != 0
}

fn query_process_exe_and_elevation(pid: u32) -> (String, bool) {
    if pid == 0 {
        return (String::new(), false);
    }
    let Ok(raw_proc) = (unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) })
    else {
        return (String::new(), false);
    };
    let proc_handle = OwnedHandle(raw_proc);

    let mut path_buf = [0u16; 1024];
    let mut len = path_buf.len() as u32;
    let exe_name = if unsafe {
        QueryFullProcessImageNameW(
            proc_handle.0,
            PROCESS_NAME_WIN32,
            PWSTR(path_buf.as_mut_ptr()),
            &mut len,
        )
    }
    .is_ok()
        && len > 0
    {
        let full = String::from_utf16_lossy(&path_buf[..len as usize]);
        full.rsplit(['\\', '/']).next().unwrap_or(&full).to_string()
    } else {
        String::new()
    };

    let mut raw_token = HANDLE::default();
    let is_elevated =
        if unsafe { OpenProcessToken(proc_handle.0, TOKEN_QUERY, &mut raw_token) }.is_ok() {
            let token = OwnedHandle(raw_token);
            is_token_elevated(token.0)
        } else {
            false
        };

    (exe_name, is_elevated)
}

/// Check whether the current process is running with elevated (Administrator) integrity.
pub fn is_current_process_elevated() -> bool {
    let mut raw_token = HANDLE::default();
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut raw_token) }.is_err() {
        return false;
    }
    let token = OwnedHandle(raw_token);
    is_token_elevated(token.0)
}

/// Inspect the current foreground window including class, title, exe name, and UIPI elevation.
pub fn get_foreground_window_info() -> ForegroundWindowInfo {
    let hwnd = unsafe { GetForegroundWindow() };
    if hwnd.0.is_null() {
        return ForegroundWindowInfo::default();
    }
    let mut pid: u32 = 0;
    unsafe {
        GetWindowThreadProcessId(hwnd, Some(&mut pid));
    }
    let class_name = read_window_class(hwnd);
    let title = read_window_text(hwnd);
    let (exe_name, is_elevated) = query_process_exe_and_elevation(pid);
    let is_poe2 = is_poe2_window(&class_name, &title, &exe_name);
    ForegroundWindowInfo {
        hwnd: hwnd.0 as isize,
        title,
        class_name,
        exe_name,
        pid,
        is_poe2,
        is_elevated,
    }
}

unsafe extern "system" fn enum_poe2_window_cb(hwnd: HWND, lparam: LPARAM) -> BOOL {
    if !IsWindowVisible(hwnd).as_bool() {
        return BOOL(1);
    }
    let class_name = read_window_class(hwnd);
    let title = read_window_text(hwnd);
    let mut pid: u32 = 0;
    GetWindowThreadProcessId(hwnd, Some(&mut pid));
    let (exe_name, _) = query_process_exe_and_elevation(pid);
    if is_poe2_window(&class_name, &title, &exe_name) {
        let out = lparam.0 as *mut isize;
        if !out.is_null() {
            *out = hwnd.0 as isize;
        }
        return BOOL(0);
    }
    BOOL(1)
}

/// Locate the first visible Path of Exile 2 window handle, if present.
pub fn find_poe2_hwnd() -> Option<isize> {
    let mut found: isize = 0;
    unsafe {
        let _ = EnumWindows(
            Some(enum_poe2_window_cb),
            LPARAM(&mut found as *mut isize as isize),
        );
    }
    if found != 0 {
        Some(found)
    } else {
        None
    }
}

/// Retrieve the current mouse cursor screen coordinates.
pub fn get_cursor_pos() -> Option<(i32, i32)> {
    let mut pt = POINT::default();
    if unsafe { GetCursorPos(&mut pt) }.is_ok() {
        Some((pt.x, pt.y))
    } else {
        None
    }
}

/// Return the OS clipboard sequence number to detect item-copy changes.
pub fn get_clipboard_sequence_number() -> u32 {
    unsafe { GetClipboardSequenceNumber() }
}

fn is_extended_vk(vk: u32) -> bool {
    matches!(
        vk,
        0xA3 | 0xA5 | 0x5B | 0x5C | 0x2D | 0x2E | 0x24 | 0x23 | 0x21 | 0x22 | 0x25..=0x28
    )
}

fn scancode_input(vk: u32, key_up: bool) -> INPUT {
    let scan = unsafe { MapVirtualKeyW(vk, MAPVK_VK_TO_VSC) } as u16;
    let mut flags = KEYBD_EVENT_FLAGS(0);
    let mut wvk = VIRTUAL_KEY(0);
    let mut wscan = scan;

    if scan != 0 {
        flags |= KEYEVENTF_SCANCODE;
        if is_extended_vk(vk) {
            flags |= KEYEVENTF_EXTENDEDKEY;
        }
    } else {
        // Fallback when a virtual key has no hardware scan code in the active layout.
        wvk = VIRTUAL_KEY(vk as u16);
        wscan = 0;
    }
    if key_up {
        flags |= KEYEVENTF_KEYUP;
    }

    INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 {
            ki: KEYBDINPUT {
                wVk: wvk,
                wScan: wscan,
                dwFlags: flags,
                time: 0,
                dwExtraInfo: 0,
            },
        },
    }
}

fn send_inputs(inputs: &[INPUT]) -> Result<()> {
    if inputs.is_empty() {
        return Ok(());
    }
    let sent = unsafe { SendInput(inputs, std::mem::size_of::<INPUT>() as i32) };
    if sent != inputs.len() as u32 {
        let code = unsafe { GetLastError().0 };
        warn!(
            sent,
            expected = inputs.len(),
            code = format_args!("{code:#010x}"),
            "SendInput failed or was partially blocked (check UIPI elevation)"
        );
        return Err(WinError::Api {
            api: "SendInput",
            code,
        });
    }
    Ok(())
}

fn release_held_modifiers() -> Result<()> {
    let candidates = [
        u32::from(VK_LCONTROL.0),
        u32::from(VK_RCONTROL.0),
        u32::from(VK_CONTROL.0),
        u32::from(VK_LMENU.0),
        u32::from(VK_RMENU.0),
        u32::from(VK_MENU.0),
        u32::from(VK_LSHIFT.0),
        u32::from(VK_RSHIFT.0),
        u32::from(VK_SHIFT.0),
        u32::from(VK_LWIN.0),
        u32::from(VK_RWIN.0),
    ];
    let seq: Vec<INPUT> = candidates
        .into_iter()
        .filter(|&vk| unsafe { GetAsyncKeyState(vk as i32) } < 0)
        .map(|vk| scancode_input(vk, true))
        .collect();
    if !seq.is_empty() {
        send_inputs(&seq)?;
        thread::sleep(Duration::from_millis(25));
    }
    Ok(())
}

fn check_poe2_foreground_and_elevation() -> Result<()> {
    let fg = get_foreground_window_info();
    if !fg.is_poe2 {
        return Err(WinError::NotForeground);
    }
    if fg.is_elevated && !is_current_process_elevated() {
        return Err(WinError::ElevationMismatch);
    }
    Ok(())
}

/// Send a single item-copy chord (`Ctrl+Alt+C` if `extended`, else `Ctrl+C`) using scan codes.
pub fn send_copy_item_chord(extended: bool) -> Result<()> {
    check_poe2_foreground_and_elevation()?;
    release_held_modifiers()?;

    let ctrl = u32::from(VK_CONTROL.0);
    let alt = u32::from(VK_MENU.0);
    let c = u32::from(VK_C.0);

    if extended {
        send_inputs(&[
            scancode_input(ctrl, false),
            scancode_input(alt, false),
            scancode_input(c, false),
        ])?;
        thread::sleep(Duration::from_millis(25));
        send_inputs(&[
            scancode_input(c, true),
            scancode_input(alt, true),
            scancode_input(ctrl, true),
        ])?;
    } else {
        send_inputs(&[scancode_input(ctrl, false), scancode_input(c, false)])?;
        thread::sleep(Duration::from_millis(25));
        send_inputs(&[scancode_input(c, true), scancode_input(ctrl, true)])?;
    }
    Ok(())
}

/// Send a single virtual key press/release while PoE 2 is foreground (e.g. `VK_U` for World Map).
pub fn send_poe2_key(vk: u32) -> Result<()> {
    check_poe2_foreground_and_elevation()?;
    release_held_modifiers()?;
    send_inputs(&[scancode_input(vk, false)])?;
    thread::sleep(Duration::from_millis(25));
    send_inputs(&[scancode_input(vk, true)])?;
    Ok(())
}

/// Read Unicode text (`CF_UNICODETEXT`) from the clipboard with 5×10ms open retries.
///
/// Returns `Ok(None)` when the clipboard is empty or holds non-text data (images/files).
pub fn read_clipboard_text() -> Result<Option<String>> {
    let _lock = ClipboardLock::acquire()?;
    if unsafe { IsClipboardFormatAvailable(CF_UNICODETEXT_FMT) }.is_err() {
        return Ok(None);
    }
    let handle = unsafe { GetClipboardData(CF_UNICODETEXT_FMT) }.map_err(|e| WinError::Api {
        api: "GetClipboardData",
        code: e.code().0 as u32,
    })?;
    let hglobal = HGLOBAL(handle.0);
    let size_bytes = unsafe { GlobalSize(hglobal) };
    if size_bytes < 2 {
        return Ok(Some(String::new()));
    }
    let ptr = unsafe { GlobalLock(hglobal) };
    if ptr.is_null() {
        let code = unsafe { GetLastError().0 };
        return Err(WinError::Api {
            api: "GlobalLock",
            code,
        });
    }
    let unit_count = size_bytes / 2;
    let slice = unsafe { std::slice::from_raw_parts(ptr.cast::<u16>(), unit_count) };
    let nul_pos = slice.iter().position(|&ch| ch == 0).unwrap_or(slice.len());
    let decoded = String::from_utf16(&slice[..nul_pos]).map_err(|_| WinError::ClipboardFormat);
    unsafe {
        let _ = GlobalUnlock(hglobal);
    }
    decoded.map(Some)
}

/// Write UTF-16 text (`CF_UNICODETEXT`) to the clipboard with 5×10ms open retries.
pub fn write_clipboard_text(text: &str) -> Result<()> {
    let mut wide: Vec<u16> = text.encode_utf16().collect();
    wide.push(0);
    let byte_len = wide.len().checked_mul(2).ok_or(WinError::ClipboardFormat)?;

    let _lock = ClipboardLock::acquire()?;
    unsafe {
        EmptyClipboard().map_err(|e| WinError::Api {
            api: "EmptyClipboard",
            code: e.code().0 as u32,
        })?;
    }

    let hmem = unsafe { GlobalAlloc(GMEM_MOVEABLE, byte_len) }.map_err(|e| WinError::Api {
        api: "GlobalAlloc",
        code: e.code().0 as u32,
    })?;
    let ptr = unsafe { GlobalLock(hmem) };
    if ptr.is_null() {
        let code = unsafe { GetLastError().0 };
        unsafe {
            let _ = GlobalFree(hmem);
        }
        return Err(WinError::Api {
            api: "GlobalLock",
            code,
        });
    }
    unsafe {
        std::ptr::copy_nonoverlapping(wide.as_ptr(), ptr.cast::<u16>(), wide.len());
        let _ = GlobalUnlock(hmem);
    }

    // Once `SetClipboardData` succeeds, the OS owns `hmem` and frees it on Empty/Close.
    if let Err(err) = unsafe { SetClipboardData(CF_UNICODETEXT_FMT, HANDLE(hmem.0)) } {
        unsafe {
            let _ = GlobalFree(hmem);
        }
        return Err(WinError::Api {
            api: "SetClipboardData",
            code: err.code().0 as u32,
        });
    }
    Ok(())
}

/// RAII backup/restore guard preserving plain-text clipboard contents across chat pastes.
#[derive(Debug)]
pub struct ClipboardGuard {
    previous: Option<String>,
    restored: bool,
}

impl ClipboardGuard {
    /// Snapshot the current clipboard text (returns `None` internally if non-text/image).
    pub fn save() -> Result<Self> {
        let previous = read_clipboard_text()?;
        Ok(Self {
            previous,
            restored: false,
        })
    }

    /// Borrow the saved text snapshot, if any.
    pub fn saved_text(&self) -> Option<&str> {
        self.previous.as_deref()
    }

    /// Restore the saved text snapshot once; non-text clipboards are left untouched.
    pub fn restore(&mut self) -> Result<()> {
        if self.restored {
            return Ok(());
        }
        self.restored = true;
        if let Some(ref text) = self.previous {
            write_clipboard_text(text)?;
        }
        Ok(())
    }
}

impl Drop for ClipboardGuard {
    fn drop(&mut self) {
        if !self.restored {
            if let Err(err) = self.restore() {
                warn!(error = %err, "failed to restore clipboard text");
            }
        }
    }
}

/// Sanitize and paste a single chat command into PoE 2 (`Enter -> Ctrl+A -> Ctrl+V -> Enter`).
///
/// Works reliably across non-US layouts (including Turkish Q) because `'/'` is pasted from
/// the clipboard rather than typed via key codes. Preserves previous text clipboard contents.
pub fn send_poe2_chat_command(cmd: &str) -> Result<()> {
    let cleaned = sanitize_chat_message(cmd);
    if cleaned.is_empty() {
        return Err(WinError::InvalidChatCommand);
    }
    check_poe2_foreground_and_elevation()?;
    release_held_modifiers()?;

    let mut guard = ClipboardGuard::save()?;
    write_clipboard_text(&cleaned)?;
    thread::sleep(Duration::from_millis(30));

    let ret = u32::from(VK_RETURN.0);
    let ctrl = u32::from(VK_CONTROL.0);
    let a = u32::from(VK_A.0);
    let v = u32::from(VK_V.0);

    let send_res = (|| -> Result<()> {
        send_inputs(&[scancode_input(ret, false), scancode_input(ret, true)])?;
        thread::sleep(Duration::from_millis(45));
        send_inputs(&[
            scancode_input(ctrl, false),
            scancode_input(a, false),
            scancode_input(a, true),
            scancode_input(ctrl, true),
        ])?;
        thread::sleep(Duration::from_millis(25));
        send_inputs(&[
            scancode_input(ctrl, false),
            scancode_input(v, false),
            scancode_input(v, true),
            scancode_input(ctrl, true),
        ])?;
        thread::sleep(Duration::from_millis(30));
        send_inputs(&[scancode_input(ret, false), scancode_input(ret, true)])?;
        thread::sleep(Duration::from_millis(120));
        Ok(())
    })();

    let restore_res = guard.restore();
    send_res?;
    if let Err(err) = restore_res {
        warn!(error = %err, "chat command sent, but clipboard restore failed");
    }
    Ok(())
}

/// F5 hideout/return action: sends `/hideout` outside hideout, or opens World Map (`U`) inside.
pub fn send_hideout_or_return(in_hideout: bool) -> Result<()> {
    if in_hideout {
        send_poe2_key(VK_U)
    } else {
        send_poe2_chat_command(format_hideout_command())
    }
}

fn update_ex_style(hwnd: HWND, set_bits: u32, clear_bits: u32) -> Result<()> {
    let current = unsafe { GetWindowLongW(hwnd, GWL_EXSTYLE) } as u32;
    let updated = (current | set_bits) & !clear_bits;
    if updated != current {
        unsafe {
            SetWindowLongW(hwnd, GWL_EXSTYLE, updated as i32);
        }
        unsafe {
            SetWindowPos(
                hwnd,
                HWND::default(),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
            .map_err(|e| WinError::Api {
                api: "SetWindowPos",
                code: e.code().0 as u32,
            })?;
        }
    }
    Ok(())
}

/// Restore and focus the running Path of Exile 2 window, verifying UIPI elevation compatibility.
///
/// Called when an interactive overlay button (`HO`, Quick Reply, whisper) needs to send input to
/// the game after clicking the overlay shifted focus away from PoE 2.
pub fn focus_poe2_window() -> Result<()> {
    if get_foreground_window_info().is_poe2 {
        return check_poe2_foreground_and_elevation();
    }
    let Some(raw_hwnd) = find_poe2_hwnd() else {
        return Err(WinError::NotForeground);
    };
    let h = hwnd_from_isize(raw_hwnd)?;
    unsafe {
        if IsIconic(h).as_bool() {
            let _ = ShowWindow(h, SW_RESTORE);
        }
        let _ = SetForegroundWindow(h);
    }
    for _ in 0..10 {
        if get_foreground_window_info().is_poe2 {
            break;
        }
        thread::sleep(Duration::from_millis(15));
    }
    check_poe2_foreground_and_elevation()
}

/// Apply overlay window extended styles suited for WebView2 DirectComposition transparent windows.
///
/// Interactive overlays (`click_through == false`) intentionally omit `WS_EX_LAYERED` and
/// `WS_EX_NOACTIVATE` so WebView2 mouse hit-testing, button clicks, and drag handles work reliably.
/// Click-through overlays (`click_through == true`) apply `WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`.
pub fn apply_overlay_styles(hwnd: isize, click_through: bool) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    let (set_bits, clear_bits) = if click_through {
        (
            WS_EX_TOOLWINDOW.0 | WS_EX_TRANSPARENT.0 | WS_EX_NOACTIVATE.0,
            0,
        )
    } else {
        (WS_EX_TOOLWINDOW.0, WS_EX_TRANSPARENT.0 | WS_EX_NOACTIVATE.0)
    };
    update_ex_style(h, set_bits, clear_bits)
}

/// Show an overlay window without stealing focus from Path of Exile 2.
pub fn show_no_activate(hwnd: isize) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    unsafe {
        let _ = ShowWindow(h, SW_SHOWNA);
    }
    set_topmost_no_activate(hwnd)
}

/// Toggle click-through (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`) without adding `WS_EX_LAYERED`.
pub fn set_click_through(hwnd: isize, enabled: bool) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    let flags = WS_EX_TRANSPARENT.0 | WS_EX_NOACTIVATE.0;
    if enabled {
        update_ex_style(h, flags, 0)
    } else {
        update_ex_style(h, 0, flags)
    }
}

/// Raise an overlay window into the topmost band without activating it.
pub fn set_topmost_no_activate(hwnd: isize) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    unsafe {
        SetWindowPos(
            h,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
        .map_err(|e| WinError::Api {
            api: "SetWindowPos",
            code: e.code().0 as u32,
        })
    }
}

/// Query the bounding rectangle of a native window in physical screen coordinates.
pub fn get_window_rect(hwnd: isize) -> Option<Rect> {
    let h = hwnd_from_isize(hwnd).ok()?;
    let mut rc = RECT::default();
    if unsafe { GetWindowRect(h, &mut rc) }.is_ok() {
        Some(Rect::new(
            rc.left,
            rc.top,
            rc.right - rc.left,
            rc.bottom - rc.top,
        ))
    } else {
        None
    }
}

/// Check whether the physical left mouse button is currently held down.
pub fn is_left_mouse_button_down() -> bool {
    (unsafe { GetAsyncKeyState(i32::from(VK_LBUTTON.0)) } as u16 & 0x8000) != 0
}

/// Move a native window without stealing focus or relying on `tao`'s modal drag loop.
pub fn move_window_no_activate(hwnd: isize, x: i32, y: i32, keep_topmost: bool) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    let (insert_after, flags) = if keep_topmost {
        (HWND_TOPMOST, SWP_NOSIZE | SWP_NOACTIVATE)
    } else {
        (HWND::default(), SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)
    };
    unsafe {
        SetWindowPos(h, insert_after, x, y, 0, 0, flags).map_err(|e| WinError::Api {
            api: "SetWindowPos",
            code: e.code().0 as u32,
        })
    }
}

/// Toggle topmost Z-order without activating the window.
pub fn set_window_topmost(hwnd: isize, topmost: bool) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    let insert_after = if topmost {
        HWND_TOPMOST
    } else {
        HWND_NOTOPMOST
    };
    unsafe {
        SetWindowPos(
            h,
            insert_after,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
        .map_err(|e| WinError::Api {
            api: "SetWindowPos",
            code: e.code().0 as u32,
        })
    }
}

/// Bring a window in front of Path of Exile 2 using `AttachThreadInput` without injecting fake Alt keys.
pub fn bring_window_to_front(hwnd: isize, topmost: bool) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    unsafe {
        if IsIconic(h).as_bool() {
            let _ = ShowWindow(h, SW_RESTORE);
        } else {
            let _ = ShowWindow(h, SW_SHOW);
        }
        let insert_after = if topmost { HWND_TOPMOST } else { HWND_TOP };
        let _ = SetWindowPos(
            h,
            insert_after,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
        );

        let fg = GetForegroundWindow();
        let fg_tid = if !fg.0.is_null() {
            GetWindowThreadProcessId(fg, None)
        } else {
            0
        };
        let cur_tid = GetCurrentThreadId();
        let attached = fg_tid != 0
            && cur_tid != 0
            && fg_tid != cur_tid
            && AttachThreadInput(fg_tid, cur_tid, true).as_bool();

        let _ = BringWindowToTop(h);
        let _ = SetForegroundWindow(h);

        if attached {
            let _ = AttachThreadInput(fg_tid, cur_tid, false);
        }
    }
    Ok(())
}

/// Opt out of Windows 11 rounded window corners (`DWMWCP_DONOTROUND`) and 1px DWM border
/// (`DWMWA_BORDER_COLOR = DWMWA_COLOR_NONE`); safe no-op on Windows 10.
pub fn disable_win11_rounded_corners(hwnd: isize) -> Result<()> {
    let h = hwnd_from_isize(hwnd)?;
    let pref = DWMWCP_DONOTROUND;
    let res = unsafe {
        DwmSetWindowAttribute(
            h,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            (&pref as *const DWM_WINDOW_CORNER_PREFERENCE).cast::<c_void>(),
            std::mem::size_of::<DWM_WINDOW_CORNER_PREFERENCE>() as u32,
        )
    };
    if let Err(err) = res {
        if err.code().0 == E_INVALIDARG_HRESULT {
            debug!("DWMWA_WINDOW_CORNER_PREFERENCE unsupported on this Windows build");
            return Ok(());
        }
        return Err(WinError::Api {
            api: "DwmSetWindowAttribute",
            code: err.code().0 as u32,
        });
    }
    let border_none = DWMWA_COLOR_NONE;
    let border_res = unsafe {
        DwmSetWindowAttribute(
            h,
            DWMWA_BORDER_COLOR,
            (&border_none as *const u32).cast::<c_void>(),
            std::mem::size_of::<u32>() as u32,
        )
    };
    if let Err(err) = border_res {
        if err.code().0 != E_INVALIDARG_HRESULT {
            debug!(code = %err.code(), "DWMWA_BORDER_COLOR could not be cleared");
        }
    }
    Ok(())
}

/// Play a custom WAV alert asynchronously via `PlaySoundW`, or the system notification sound.
pub fn play_alert_sound(wav_path: Option<&Path>) -> Result<()> {
    match wav_path {
        Some(path) => {
            let mut wide: Vec<u16> = path.as_os_str().to_string_lossy().encode_utf16().collect();
            wide.push(0);
            let ok = unsafe {
                PlaySoundW(
                    PCWSTR(wide.as_ptr()),
                    HMODULE::default(),
                    SND_FILENAME | SND_ASYNC | SND_NODEFAULT,
                )
            };
            if !ok.as_bool() {
                warn!(path = %path.display(), "PlaySoundW failed for custom WAV");
            }
            Ok(())
        }
        None => {
            let ok = unsafe {
                PlaySoundW(
                    w!("SystemAsterisk"),
                    HMODULE::default(),
                    SND_ALIAS | SND_ASYNC | SND_NODEFAULT,
                )
            };
            if !ok.as_bool() {
                debug!("PlaySoundW failed for SystemAsterisk alias");
            }
            Ok(())
        }
    }
}

/// Single-instance guard holding the legacy `Local\PoE2ExaltOverlaySingleInstance` mutex.
#[derive(Debug)]
pub struct LegacyInstanceGuard(HANDLE);

// Safe because `CreateMutexW` is called with `bInitialOwner = false`; this handle only keeps
// the named kernel object alive and is closed (not released) on drop, never mutated via `&self`.
unsafe impl Send for LegacyInstanceGuard {}
unsafe impl Sync for LegacyInstanceGuard {}

impl LegacyInstanceGuard {
    /// Attempt to acquire the legacy single-instance named mutex without blocking.
    ///
    /// Returns `Ok(None)` when another v1.x or v2.x instance already holds the mutex.
    pub fn try_acquire() -> Result<Option<Self>> {
        let handle =
            unsafe { CreateMutexW(None, false, w!("Local\\PoE2ExaltOverlaySingleInstance")) }
                .map_err(|e| WinError::Api {
                    api: "CreateMutexW",
                    code: e.code().0 as u32,
                })?;
        let last_err = unsafe { GetLastError() };
        if last_err == ERROR_ALREADY_EXISTS {
            unsafe {
                let _ = CloseHandle(handle);
            }
            return Ok(None);
        }
        Ok(Some(Self(handle)))
    }
}

impl Drop for LegacyInstanceGuard {
    fn drop(&mut self) {
        if !self.0.is_invalid() && !self.0 .0.is_null() {
            unsafe {
                let _ = CloseHandle(self.0);
            }
        }
    }
}
