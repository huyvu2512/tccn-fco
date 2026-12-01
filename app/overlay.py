from __future__ import annotations

import ctypes
import tkinter as tk
from typing import Callable, Optional

from .config import AppProfile

TRANSPARENT_KEY = "#010203"


def _make_click_through(win: tk.Toplevel) -> None:
    """Set WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE so clicks pass straight through."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_NOACTIVATE = 0x08000000
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        )
    except Exception:
        pass

MARKER_COLORS = {
    "1": "#00C853",  # Green - Đăng ký lại
    "2": "#FF3D00",  # Deep Orange - Mua / Bán cầu thủ
    "3": "#607D8B",  # Slate - Nút hủy
}


class OverlayWindow:
    """
    Transparent overlay bounded strictly to the FC ONLINE window rectangle,
    showing placed numbered circular markers (1..3) and ROI boxes (K1..K3).
    """

    def __init__(
        self,
        master: tk.Misc,
        profile: AppProfile,
        screen_w: int,
        screen_h: int,
        on_change: Optional[Callable[[], None]] = None,
    ) -> None:
        self.master = master
        self.profile = profile
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.on_change = on_change

        self.ox = 0
        self.oy = 0
        self.ow = screen_w
        self.oh = screen_h

        self.win: Optional[tk.Toplevel] = None
        self.canvas: Optional[tk.Canvas] = None
        self._visible = False

        # Drag state
        self._drag_kind: Optional[str] = None  # "marker" | "roi_move" | "roi_resize"
        self._drag_key: Optional[str] = None
        self._drag_offset_x = 0
        self._drag_offset_y = 0

    @property
    def is_visible(self) -> bool:
        return self._visible and self.win is not None

    def set_bounds(self, left: int, top: int, right: int, bottom: int) -> None:
        w = max(200, right - left)
        h = max(200, bottom - top)
        changed = (left != self.ox or top != self.oy or w != self.ow or h != self.oh)
        self.ox, self.oy, self.ow, self.oh = left, top, w, h
        if self.win is not None and changed:
            self.win.geometry(f"{self.ow}x{self.oh}+{self.ox}+{self.oy}")
            if self.canvas is not None:
                self.canvas.configure(width=self.ow, height=self.oh)
            self.redraw()

    def show(self, profile: AppProfile) -> None:
        self.profile = profile
        if self.win is None:
            self._create_window()
        else:
            self.win.geometry(f"{self.ow}x{self.oh}+{self.ox}+{self.oy}")
        self.redraw()
        self.win.deiconify()
        self.win.lift()
        self._visible = True

    def hide(self) -> None:
        if self.win is not None:
            self.win.withdraw()
        self._visible = False

    def destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.canvas = None
        self._visible = False

    def _create_window(self) -> None:
        win = tk.Toplevel(self.master)
        win.title("TCCN Overlay")
        win.geometry(f"{self.ow}x{self.oh}+{self.ox}+{self.oy}")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.65)
        win.configure(bg=TRANSPARENT_KEY)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)

        canvas = tk.Canvas(
            win,
            width=self.ow,
            height=self.oh,
            bg=TRANSPARENT_KEY,
            highlightthickness=0,
            cursor="crosshair",
        )
        canvas.pack(fill="both", expand=True)

        canvas.bind("<ButtonPress-1>", self._on_press)
        canvas.bind("<B1-Motion>", self._on_drag)
        canvas.bind("<ButtonRelease-1>", self._on_release)

        self.win = win
        self.canvas = canvas

    def redraw(self) -> None:
        if self.canvas is None:
            return
        self.canvas.delete("all")

        # Draw ROI rectangles first (transparent interior & transparent text label)
        for key, roi in self.profile.rois.items():
            if not roi.is_set:
                continue
            x1, y1 = roi.x - self.ox, roi.y - self.oy
            x2, y2 = x1 + roi.w, y1 + roi.h
            self.canvas.create_rectangle(
                x1, y1, x2, y2, outline=roi.color, width=2, tags=(f"roi:{key}",)
            )
            label_y = max(10, y1 - 9)
            self.canvas.create_text(
                x1 + 2, label_y,
                text=roi.name, anchor="w", fill=roi.color, font=("Segoe UI", 8, "bold"),
                tags=(f"roi_move:{key}",)
            )
            hs = 8
            self.canvas.create_rectangle(
                x2 - hs, y2 - hs, x2 + 2, y2 + 2,
                fill=roi.color, outline="#FFFFFF", width=1, tags=(f"roi_resize:{key}",)
            )

        # Draw semi-transparent numbered circular markers + transparent text label
        r = 12
        for key, m in self.profile.markers.items():
            if not m.is_set:
                continue
            color = MARKER_COLORS.get(key, "#38BDF8")
            cx, cy = m.x - self.ox, m.y - self.oy
            self.canvas.create_oval(
                cx - r, cy - r, cx + r, cy + r,
                fill=color, outline="#FFFFFF", width=2, tags=(f"marker:{key}",)
            )
            self.canvas.create_text(
                cx, cy, text=str(m.id), fill="#FFFFFF", font=("Segoe UI", 10, "bold"),
                tags=(f"marker:{key}",)
            )
            self.canvas.create_text(
                cx + r + 6, cy, text=m.name, anchor="w", fill=color,
                font=("Segoe UI", 8, "bold"), tags=(f"marker:{key}",)
            )

    def _hit_test(self, lx: int, ly: int) -> tuple[Optional[str], Optional[str]]:
        sx, sy = lx + self.ox, ly + self.oy
        r = 17
        for key, m in reversed(list(self.profile.markers.items())):
            if not m.is_set:
                continue
            if (sx - m.x) ** 2 + (sy - m.y) ** 2 <= r * r:
                return "marker", key

        for key, roi in self.profile.rois.items():
            if not roi.is_set:
                continue
            x2, y2 = roi.x + roi.w, roi.y + roi.h
            if x2 - 14 <= sx <= x2 + 8 and y2 - 14 <= sy <= y2 + 8:
                return "roi_resize", key

        for key, roi in self.profile.rois.items():
            if not roi.is_set:
                continue
            if roi.x - 4 <= sx <= roi.x + max(roi.w, 120) and roi.y - 22 <= sy <= roi.y + roi.h + 4:
                return "roi_move", key

        return None, None

    def _on_press(self, event: tk.Event) -> None:
        kind, key = self._hit_test(event.x, event.y)
        self._drag_kind = kind
        self._drag_key = key
        sx, sy = event.x + self.ox, event.y + self.oy
        if kind == "marker" and key:
            m = self.profile.markers[key]
            self._drag_offset_x = sx - m.x
            self._drag_offset_y = sy - m.y
        elif kind == "roi_move" and key:
            roi = self.profile.rois[key]
            self._drag_offset_x = sx - roi.x
            self._drag_offset_y = sy - roi.y

    def _on_drag(self, event: tk.Event) -> None:
        if not self._drag_kind or not self._drag_key:
            return
        sx, sy = event.x + self.ox, event.y + self.oy
        if self._drag_kind == "marker":
            m = self.profile.markers[self._drag_key]
            m.x = max(self.ox, min(self.ox + self.ow - 1, sx - self._drag_offset_x))
            m.y = max(self.oy, min(self.oy + self.oh - 1, sy - self._drag_offset_y))
        elif self._drag_kind == "roi_move":
            roi = self.profile.rois[self._drag_key]
            roi.x = max(self.ox, min(self.ox + self.ow - roi.w, sx - self._drag_offset_x))
            roi.y = max(self.oy, min(self.oy + self.oh - roi.h, sy - self._drag_offset_y))
        elif self._drag_kind == "roi_resize":
            roi = self.profile.rois[self._drag_key]
            roi.w = max(28, min(self.ox + self.ow - roi.x, sx - roi.x))
            roi.h = max(18, min(self.oy + self.oh - roi.y, sy - roi.y))

        self.redraw()

    def _on_release(self, _event: tk.Event) -> None:
        if self._drag_kind and self.on_change:
            self.on_change()
        self._drag_kind = None
        self._drag_key = None


class SinglePointPicker:
    """Fullscreen translucent picker: 1 click anywhere places the numbered circle."""

    def __init__(
        self,
        master: tk.Misc,
        screen_w: int,
        screen_h: int,
        marker_id: int,
        label: str,
        color: str,
        on_picked: Callable[[int, int], None],
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_picked = on_picked
        self.on_cancel = on_cancel
        self.marker_id = marker_id
        self.color = color

        self.win = tk.Toplevel(master)
        self.win.geometry(f"{screen_w}x{screen_h}+0+0")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.30)
        self.win.configure(bg="#000000")

        self.canvas = tk.Canvas(
            self.win, width=screen_w, height=screen_h, bg="#000000", highlightthickness=0, cursor="crosshair"
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_rectangle(
            screen_w // 2 - 260, 14, screen_w // 2 + 260, 50, fill="#0F172A", outline=color, width=2
        )
        self.canvas.create_text(
            screen_w // 2,
            32,
            text=f"CLICK CHUỘT TRÁI để đặt: {label}   |   Chuột phải / ESC để hủy",
            fill="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
        )

        self.win.bind("<Motion>", self._on_motion)
        self.win.bind("<ButtonPress-1>", self._on_click)
        self.win.bind("<ButtonPress-3>", self._cancel)
        self.win.bind("<Escape>", self._cancel)
        self.win.focus_force()

    def _on_motion(self, event: tk.Event) -> None:
        self.canvas.delete("preview")
        r = 16
        x, y = event.x, event.y
        self.canvas.create_oval(
            x - r, y - r, x + r, y + r, fill=self.color, outline="#FFFFFF", width=2, tags=("preview",)
        )
        self.canvas.create_text(
            x, y, text=str(self.marker_id), fill="#FFFFFF", font=("Segoe UI", 11, "bold"), tags=("preview",)
        )

    def _on_click(self, event: tk.Event) -> None:
        x, y = int(event.x), int(event.y)
        self.win.destroy()
        self.on_picked(x, y)

    def _cancel(self, _event: tk.Event) -> None:
        self.win.destroy()
        if self.on_cancel:
            self.on_cancel()


class VirtualCursorOverlay:
    """
    Click-through virtual cursor overlay showing where the background engine
    is hovering or clicking in real time without touching the physical mouse.
    """

    def __init__(self, master: tk.Misc) -> None:
        self.master = master
        self.win: Optional[tk.Toplevel] = None
        self.canvas: Optional[tk.Canvas] = None
        self._visible = False
        self._ripple_job: Optional[str] = None

    def _ensure_win(self) -> None:
        if self.win is not None:
            return
        win = tk.Toplevel(self.master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=TRANSPARENT_KEY)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)
        canvas = tk.Canvas(win, width=160, height=56, bg=TRANSPARENT_KEY, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        self.win = win
        self.canvas = canvas
        _make_click_through(win)

    def show_action(self, kind: str, x: int, y: int, label: str) -> None:
        self._ensure_win()
        assert self.win is not None and self.canvas is not None
        if self._ripple_job is not None:
            try:
                self.master.after_cancel(self._ripple_job)
            except Exception:
                pass
            self._ripple_job = None

        # Tip of arrow sits at (14, 14) inside the 160x56 canvas, offset 2px so OCR isn't blocked
        ox, oy = x - 14, y - 14
        self.win.geometry(f"160x56+{ox}+{oy}")
        self.win.deiconify()
        self.win.lift()
        self._visible = True
        self._draw(kind, label, ripple=True)

        if kind == "click":
            self._ripple_job = self.master.after(200, lambda: self._draw(kind, label, ripple=False))

    def _draw(self, kind: str, label: str, ripple: bool) -> None:
        if self.canvas is None or not self._visible:
            return
        self.canvas.delete("all")
        tip_x, tip_y = 14, 14

        if kind == "click" and ripple:
            self.canvas.create_oval(
                tip_x - 11, tip_y - 11, tip_x + 11, tip_y + 11,
                outline="#22C55E" if "ĐK" in label or "Max" in label or "Min" in label else "#FF3D00",
                width=2,
            )

        arrow_color = "#00E5FF" if kind == "hover" else "#22C55E"
        if "Hủy" in label:
            arrow_color = "#94A3B8"
        elif "Mua" in label or "Bán" in label:
            arrow_color = "#FF5252"

        # Crisp pointer arrow pointing up-left to (tip_x, tip_y), body extends down-right
        pts = [
            tip_x + 2, tip_y + 2,
            tip_x + 2, tip_y + 20,
            tip_x + 7, tip_y + 15,
            tip_x + 12, tip_y + 23,
            tip_x + 15, tip_y + 21,
            tip_x + 10, tip_y + 13,
            tip_x + 17, tip_y + 13,
        ]
        self.canvas.create_polygon(pts, fill=arrow_color, outline="#FFFFFF", width=1)
        if label:
            self.canvas.create_text(
                tip_x + 22, tip_y + 14, text=label, anchor="w", fill=arrow_color, font=("Segoe UI", 9, "bold")
            )

    def hide(self) -> None:
        if self.win is not None and self._visible:
            self.win.withdraw()
        self._visible = False

    def destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.canvas = None
        self._visible = False


class ClockOverlay:
    """Transparent click-through real-time HH:MM:SS clock at top-right of FC ONLINE."""

    def __init__(self, master: tk.Misc) -> None:
        self.master = master
        self.win: Optional[tk.Toplevel] = None
        self.lbl: Optional[tk.Label] = None
        self._visible = False

    def _ensure_win(self) -> None:
        if self.win is not None:
            return
        win = tk.Toplevel(self.master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=TRANSPARENT_KEY)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)
        lbl = tk.Label(
            win,
            text="00:00:00",
            bg=TRANSPARENT_KEY,
            fg="#FFFFFF",
            font=("Segoe UI", 16, "bold"),
        )
        lbl.pack()
        self.win = win
        self.lbl = lbl
        _make_click_through(win)

    def update_clock(self, right: int, top: int, time_str: str) -> None:
        self._ensure_win()
        assert self.win is not None and self.lbl is not None
        self.lbl.configure(text=time_str)
        # Position neatly at top-right inside FC ONLINE window with right padding
        x = max(0, right - 148)
        y = max(0, top + 38)
        self.win.geometry(f"+{x}+{y}")
        if not self._visible:
            self.win.deiconify()
            self.win.lift()
            self._visible = True

    def hide(self) -> None:
        if self.win is not None and self._visible:
            self.win.withdraw()
        self._visible = False

    def destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.lbl = None
        self._visible = False


class SingleRoiPicker:
    """Fullscreen translucent picker: drag a rectangle to define an ROI box."""

    def __init__(
        self,
        master: tk.Misc,
        screen_w: int,
        screen_h: int,
        label: str,
        color: str,
        on_picked: Callable[[int, int, int, int], None],
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_picked = on_picked
        self.on_cancel = on_cancel
        self.color = color
        self._start_x = 0
        self._start_y = 0
        self._dragging = False

        self.win = tk.Toplevel(master)
        self.win.geometry(f"{screen_w}x{screen_h}+0+0")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.30)
        self.win.configure(bg="#000000")

        self.canvas = tk.Canvas(
            self.win, width=screen_w, height=screen_h, bg="#000000", highlightthickness=0, cursor="crosshair"
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_rectangle(
            screen_w // 2 - 270, 14, screen_w // 2 + 270, 50, fill="#0F172A", outline=color, width=2
        )
        self.canvas.create_text(
            screen_w // 2,
            32,
            text=f"KÉO CHUỘT TRÁI chọn khung cho: {label}   |   Chuột phải / ESC để hủy",
            fill="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
        )

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.win.bind("<ButtonPress-3>", self._cancel)
        self.win.bind("<Escape>", self._cancel)
        self.win.focus_force()

    def _on_press(self, event: tk.Event) -> None:
        self._start_x = int(event.x)
        self._start_y = int(event.y)
        self._dragging = True

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragging:
            return
        self.canvas.delete("rect")
        self.canvas.create_rectangle(
            self._start_x, self._start_y, event.x, event.y,
            outline=self.color, width=3, tags=("rect",)
        )

    def _on_release(self, event: tk.Event) -> None:
        if not self._dragging:
            return
        self._dragging = False
        x1 = min(self._start_x, int(event.x))
        y1 = min(self._start_y, int(event.y))
        x2 = max(self._start_x, int(event.x))
        y2 = max(self._start_y, int(event.y))
        w = max(20, x2 - x1)
        h = max(16, y2 - y1)
        self.win.destroy()
        self.on_picked(x1, y1, w, h)

    def _cancel(self, _event: tk.Event) -> None:
        self.win.destroy()
        if self.on_cancel:
            self.on_cancel()


class VirtualCursorOverlay:
    """
    Click-through virtual cursor overlay showing where the background engine
    is hovering or clicking in real time without touching the physical mouse.
    """

    def __init__(self, master: tk.Misc) -> None:
        self.master = master
        self.win: Optional[tk.Toplevel] = None
        self.canvas: Optional[tk.Canvas] = None
        self._visible = False
        self._ripple_job: Optional[str] = None

    def _ensure_win(self) -> None:
        if self.win is not None:
            return
        win = tk.Toplevel(self.master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=TRANSPARENT_KEY)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)
        canvas = tk.Canvas(win, width=160, height=56, bg=TRANSPARENT_KEY, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        self.win = win
        self.canvas = canvas
        _make_click_through(win)

    def show_action(self, kind: str, x: int, y: int, label: str) -> None:
        self._ensure_win()
        assert self.win is not None and self.canvas is not None
        if self._ripple_job is not None:
            try:
                self.master.after_cancel(self._ripple_job)
            except Exception:
                pass
            self._ripple_job = None

        # Tip of arrow sits at (14, 14) inside the 160x56 canvas, offset 2px so OCR isn't blocked
        ox, oy = x - 14, y - 14
        self.win.geometry(f"160x56+{ox}+{oy}")
        self.win.deiconify()
        self.win.lift()
        self._visible = True
        self._draw(kind, label, ripple=True)

        if kind == "click":
            self._ripple_job = self.master.after(200, lambda: self._draw(kind, label, ripple=False))

    def _draw(self, kind: str, label: str, ripple: bool) -> None:
        if self.canvas is None or not self._visible:
            return
        self.canvas.delete("all")
        tip_x, tip_y = 14, 14

        if kind == "click" and ripple:
            self.canvas.create_oval(
                tip_x - 11, tip_y - 11, tip_x + 11, tip_y + 11,
                outline="#22C55E" if "ĐK" in label or "Max" in label or "Min" in label else "#FF3D00",
                width=2,
            )

        arrow_color = "#00E5FF" if kind == "hover" else "#22C55E"
        if "Hủy" in label:
            arrow_color = "#94A3B8"
        elif "Mua" in label or "Bán" in label:
            arrow_color = "#FF5252"

        # Crisp pointer arrow pointing up-left to (tip_x, tip_y), body extends down-right
        pts = [
            tip_x + 2, tip_y + 2,
            tip_x + 2, tip_y + 20,
            tip_x + 7, tip_y + 15,
            tip_x + 12, tip_y + 23,
            tip_x + 15, tip_y + 21,
            tip_x + 10, tip_y + 13,
            tip_x + 17, tip_y + 13,
        ]
        self.canvas.create_polygon(pts, fill=arrow_color, outline="#FFFFFF", width=1)
        if label:
            self.canvas.create_text(
                tip_x + 22, tip_y + 14, text=label, anchor="w", fill=arrow_color, font=("Segoe UI", 9, "bold")
            )

    def hide(self) -> None:
        if self.win is not None and self._visible:
            self.win.withdraw()
        self._visible = False

    def destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.canvas = None
        self._visible = False


class ClockOverlay:
    """Transparent click-through real-time HH:MM:SS clock at top-right of FC ONLINE."""

    def __init__(self, master: tk.Misc) -> None:
        self.master = master
        self.win: Optional[tk.Toplevel] = None
        self.lbl: Optional[tk.Label] = None
        self._visible = False

    def _ensure_win(self) -> None:
        if self.win is not None:
            return
        win = tk.Toplevel(self.master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=TRANSPARENT_KEY)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)
        lbl = tk.Label(
            win,
            text="00:00:00",
            bg=TRANSPARENT_KEY,
            fg="#FFFFFF",
            font=("Segoe UI", 16, "bold"),
        )
        lbl.pack()
        self.win = win
        self.lbl = lbl
        _make_click_through(win)

    def update_clock(self, right: int, top: int, time_str: str) -> None:
        self._ensure_win()
        assert self.win is not None and self.lbl is not None
        self.lbl.configure(text=time_str)
        # Position neatly at top-right inside FC ONLINE window with right padding
        x = max(0, right - 148)
        y = max(0, top + 38)
        self.win.geometry(f"+{x}+{y}")
        if not self._visible:
            self.win.deiconify()
            self.win.lift()
            self._visible = True

    def hide(self) -> None:
        if self.win is not None and self._visible:
            self.win.withdraw()
        self._visible = False

    def destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.lbl = None
        self._visible = False
