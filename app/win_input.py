from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

VK_F8 = 0x77
VK_F9 = 0x78
VK_ESCAPE = 0x1B

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001

ULONG_PTR = ctypes.POINTER(ctypes.c_ulong)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


def enable_dpi_awareness() -> None:
    """Make process Per-Monitor DPI aware so screen coordinates match mss 1:1."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def is_admin() -> bool:
    """Return True if running with Administrator privileges."""
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_screen_size() -> tuple[int, int]:
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def _to_absolute_coords(x: int, y: int) -> tuple[int, int]:
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) or user32.GetSystemMetrics(0)
    vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) or user32.GetSystemMetrics(1)
    nx = int(((x - vx) * 65535) / max(1, vw - 1))
    ny = int(((y - vy) * 65535) / max(1, vh - 1))
    return nx, ny


def move_mouse(x: int, y: int) -> None:
    """Move cursor to absolute screen coordinates using SendInput."""
    nx, ny = _to_absolute_coords(x, y)
    extra = ctypes.c_ulong(0)
    inp = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=nx,
                dy=ny,
                mouseData=0,
                dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                time=0,
                dwExtraInfo=ctypes.pointer(extra),
            )
        ),
    )
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def click_at(x: int, y: int, move_delay_s: float = 0.02, hold_s: float = 0.02) -> None:
    """Move cursor to (x, y) and perform a left click via SendInput."""
    move_mouse(x, y)
    if move_delay_s > 0:
        time.sleep(move_delay_s)

    extra = ctypes.c_ulong(0)
    down = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=0,
                dy=0,
                mouseData=0,
                dwFlags=MOUSEEVENTF_LEFTDOWN,
                time=0,
                dwExtraInfo=ctypes.pointer(extra),
            )
        ),
    )
    up = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=0,
                dy=0,
                mouseData=0,
                dwFlags=MOUSEEVENTF_LEFTUP,
                time=0,
                dwExtraInfo=ctypes.pointer(extra),
            )
        ),
    )
    user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    if hold_s > 0:
        time.sleep(hold_s)
    user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))


def is_key_pressed(vk_code: int) -> bool:
    """Check if a virtual key is currently pressed (high bit set)."""
    return bool(user32.GetAsyncKeyState(vk_code) & 0x8000)


def beep(freq: int = 1100, duration_ms: int = 220) -> None:
    try:
        import winsound

        winsound.Beep(freq, duration_ms)
    except Exception:
        pass


def list_windows() -> list[tuple[int, str]]:
    """Return list of (hwnd, title) for all visible top-level windows with titles."""
    results: list[tuple[int, str]] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if title:
                    results.append((hwnd, title))
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    return results


def find_window_by_title(title_substr: str) -> int:
    """Find visible HWND matching title (exact match first, then substring), or 0."""
    if not title_substr:
        return 0
    needle = title_substr.strip().lower()
    windows = list_windows()
    for hwnd, title in windows:
        if title.strip().lower() == needle:
            return hwnd
    for hwnd, title in windows:
        if needle in title.lower():
            return hwnd
    return 0


def window_from_point(x: int, y: int) -> int:
    """Get HWND at screen coordinate (x, y)."""
    pt = wintypes.POINT(int(x), int(y))
    return int(user32.WindowFromPoint(pt))


def get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) of hwnd in screen coordinates."""
    rect = wintypes.RECT()
    if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    return 0, 0, get_screen_size()[0], get_screen_size()[1]


def is_window_minimized(hwnd: int) -> bool:
    return bool(hwnd and user32.IsIconic(hwnd))


def get_foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow())


def get_root_hwnd(hwnd: int) -> int:
    """Return top-level root HWND (GA_ROOT = 2) for a widget/window."""
    return int(user32.GetAncestor(hwnd, 2)) if hwnd else 0


def is_point_on_window(hwnd: int, x: int, y: int) -> bool:
    """Return True if screen point (x, y) hits hwnd or one of its child windows."""
    if not hwnd:
        return False
    pt_hwnd = window_from_point(x, y)
    if not pt_hwnd:
        return False
    return pt_hwnd == hwnd or get_root_hwnd(pt_hwnd) == hwnd


def _make_lparam(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def screen_to_client(hwnd: int, screen_x: int, screen_y: int) -> tuple[int, int]:
    pt = wintypes.POINT(int(screen_x), int(screen_y))
    user32.ScreenToClient(hwnd, ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def resolve_target_hwnd(top_hwnd: int, screen_x: int, screen_y: int) -> int:
    """Resolve the deepest child HWND at (screen_x, screen_y) inside top_hwnd."""
    if not top_hwnd:
        return window_from_point(screen_x, screen_y)
    cur = top_hwnd
    for _ in range(8):
        cx, cy = screen_to_client(cur, screen_x, screen_y)
        pt = wintypes.POINT(cx, cy)
        child = int(user32.ChildWindowFromPointEx(cur, pt, 0x0001 | 0x0002))  # SKIPINVISIBLE | SKIPDISABLED
        if not child or child == cur:
            break
        cur = child
    return cur


def bg_hover(hwnd: int, screen_x: int, screen_y: int) -> None:
    """Send background WM_MOUSEMOVE to the child HWND without moving the physical cursor."""
    target = resolve_target_hwnd(hwnd, screen_x, screen_y)
    if not target:
        return
    cx, cy = screen_to_client(target, screen_x, screen_y)
    user32.PostMessageW(target, WM_MOUSEMOVE, 0, _make_lparam(cx, cy))


def bg_click(hwnd: int, screen_x: int, screen_y: int, hold_s: float = 0.045) -> None:
    """Send background mouse move + left click to the child HWND without moving the physical cursor."""
    target = resolve_target_hwnd(hwnd, screen_x, screen_y)
    if not target:
        return
    cx, cy = screen_to_client(target, screen_x, screen_y)
    lp = _make_lparam(cx, cy)
    user32.PostMessageW(target, WM_MOUSEMOVE, 0, lp)
    user32.PostMessageW(target, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    if hold_s > 0:
        time.sleep(hold_s)
    user32.PostMessageW(target, WM_LBUTTONUP, 0, lp)
