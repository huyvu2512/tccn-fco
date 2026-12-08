from __future__ import annotations

import ctypes
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox
from typing import Dict

import customtkinter as ctk

from .config import AppProfile, ProfileManager
from .engine import ScanSnapshot, SnipeEngine
from .overlay import (
    MARKER_COLORS,
    ClockOverlay,
    OverlayWindow,
    SinglePointPicker,
    SingleRoiPicker,
    VirtualCursorOverlay,
)
from .updater import (
    APP_VERSION,
    ReleaseInfo,
    check_for_update_async,
    download_update,
    launch_update_script,
)
from .vision import ScreenVision, format_bp
from .win_input import (
    VK_F8,
    VK_F9,
    find_window_by_title,
    get_foreground_hwnd,
    get_root_hwnd,
    get_screen_size,
    get_window_rect,
    is_key_pressed,
    is_point_on_window,
    is_window_minimized,
    list_windows,
)


class MainApp(ctk.CTk):
    """Minimal compact control panel for FC Online TTCN Auto Snipe Tool."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.screen_w, self.screen_h = get_screen_size()
        self.profile_mgr = ProfileManager()
        self.profile: AppProfile = self.profile_mgr.load("default")

        self.vision = ScreenVision()
        self.engine = SnipeEngine(
            vision=self.vision,
            on_log=lambda msg: self.after(0, self.append_log, msg),
            on_snapshot=lambda snap: self.after(0, self._on_snapshot, snap),
            on_stopped=lambda reason: self.after(0, self._on_engine_stopped, reason),
            on_cursor=lambda kind, x, y, lbl: self.after(0, self._on_virtual_cursor, kind, x, y, lbl),
        )
        self.overlay = OverlayWindow(
            self,
            self.profile,
            self.screen_w,
            self.screen_h,
            on_change=self._on_overlay_dragged,
        )
        self.vcursor = VirtualCursorOverlay(self)
        self.clock_overlay = ClockOverlay(self)

        self._f8_down = False
        self._f9_down = False
        self._overlay_user_enabled = True
        self._picking = False

        self.title(f"TCCN FCO v{APP_VERSION}")
        self.geometry("380x535+20+60")
        self.minsize(360, 505)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._apply_window_icon()

        self._build_ui()
        self._load_profile_into_ui()
        self._auto_detect_game_window()
        self._poll_hotkeys()
        check_for_update_async(lambda info: self.after(0, self._on_update_found, info))

    def _build_ui(self) -> None:
        # --- Top Bar: Mua/Bán + Bắt đầu ---
        r3 = ctk.CTkFrame(self)
        r3.pack(fill="x", padx=8, pady=(8, 3))

        self.mode_var = tk.StringVar(value="Mua" if self.profile.mode == "buy" else "Bán")
        ctk.CTkSegmentedButton(
            r3, values=["Mua", "Bán"], variable=self.mode_var,
            command=self._on_mode_change, width=100, height=26
        ).pack(side="left", padx=(6, 6), pady=5)

        self.start_btn = ctk.CTkButton(
            r3, text="BẮT ĐẦU (F8)", height=26, fg_color="#16A34A", hover_color="#15803D",
            font=("Segoe UI", 11, "bold"), command=self._toggle_engine
        )
        self.start_btn.pack(side="right", padx=6, fill="x", expand=True)

        # --- Options Row: Khung | Chuột ảo | Đồng hồ ---
        r_opts = ctk.CTkFrame(self)
        r_opts.pack(fill="x", padx=8, pady=(0, 3))

        self.overlay_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r_opts, text="Khung", variable=self.overlay_var, command=self._on_overlay_checkbox,
            width=72, checkbox_width=16, checkbox_height=16
        ).pack(side="left", padx=(8, 12), pady=4)

        self.vcursor_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r_opts, text="Chuột ảo", variable=self.vcursor_var,
            width=84, checkbox_width=16, checkbox_height=16
        ).pack(side="left", padx=8, pady=4)

        self.clock_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            r_opts, text="Đồng hồ", variable=self.clock_var, command=self._sync_clock_overlay,
            width=84, checkbox_width=16, checkbox_height=16
        ).pack(side="left", padx=8, pady=4)

        # --- Speed Row: Min/Max delay (seconds) ---
        r_spd = ctk.CTkFrame(self)
        r_spd.pack(fill="x", padx=8, pady=(0, 3))
        ctk.CTkLabel(r_spd, text="Nghỉ giữa vòng (s):", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(8, 6), pady=4)

        vcmd = (self.register(lambda p: p == "" or p.isdigit()), "%P")
        self.min_delay_entry = ctk.CTkEntry(
            r_spd, width=46, height=24, justify="center", font=("Consolas", 11),
            validate="key", validatecommand=vcmd
        )
        self.min_delay_entry.pack(side="left", padx=2)
        ctk.CTkLabel(r_spd, text="→", font=("Segoe UI", 11, "bold")).pack(side="left", padx=4)
        self.max_delay_entry = ctk.CTkEntry(
            r_spd, width=46, height=24, justify="center", font=("Consolas", 11),
            validate="key", validatecommand=vcmd
        )
        self.max_delay_entry.pack(side="left", padx=2)

        # --- Time Window Row: Canh giờ Chẵn / Lẻ (session-only, reset every launch) ---
        r_win = ctk.CTkFrame(self)
        r_win.pack(fill="x", padx=8, pady=(0, 3))
        ctk.CTkLabel(r_win, text="Canh giờ:", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(8, 6), pady=4)
        self.parity_var = tk.StringVar(value="Không")
        ctk.CTkSegmentedButton(
            r_win, values=["Không", "Chẵn", "Lẻ"], variable=self.parity_var,
            width=140, height=24
        ).pack(side="left", padx=2)

        self.win_min_start_entry = ctk.CTkEntry(
            r_win, width=38, height=24, justify="center", font=("Consolas", 11),
            validate="key", validatecommand=vcmd
        )
        self.win_min_start_entry.pack(side="left", padx=(8, 2))
        ctk.CTkLabel(r_win, text="-", font=("Segoe UI", 11, "bold")).pack(side="left", padx=2)
        self.win_min_end_entry = ctk.CTkEntry(
            r_win, width=38, height=24, justify="center", font=("Consolas", 11),
            validate="key", validatecommand=vcmd
        )
        self.win_min_end_entry.pack(side="left", padx=2)

        self.min_delay_entry.bind("<KeyRelease>", self._on_min_delay_key)
        self.min_delay_entry.bind("<FocusOut>", lambda _e: self._sync_ui_to_profile())
        self.max_delay_entry.bind("<FocusOut>", lambda _e: self._sync_ui_to_profile())
        self.min_delay_entry.bind("<Return>", lambda _e: self.focus_set())
        self.max_delay_entry.bind("<Return>", lambda _e: self.focus_set())
        self.win_min_start_entry.bind("<Return>", lambda _e: self.focus_set())
        self.win_min_end_entry.bind("<Return>", lambda _e: self.focus_set())
        self.bind("<Button-1>", self._unfocus_entries_on_click, add="+")

        # --- Tabs ---
        self.tabs = ctk.CTkTabview(self, height=280)
        self.tabs.pack(fill="both", expand=True, padx=8, pady=3)
        tab_pos = self.tabs.add("Vị trí & Khung")
        tab_log = self.tabs.add("Log")

        # Tab 1: 3 Buttons + 3 ROIs
        self.marker_labels: Dict[str, ctk.CTkLabel] = {}
        for k in ["1", "2", "3"]:
            row = ctk.CTkFrame(tab_pos, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=3)
            lbl = ctk.CTkLabel(row, text="", anchor="w", font=("Consolas", 11))
            lbl.pack(side="left", fill="x", expand=True)
            ctk.CTkButton(
                row, text="Đặt", width=50, height=24, fg_color="#0284C7", hover_color="#0369A1",
                command=lambda key=k: self._pick_single_marker(key)
            ).pack(side="right")
            self.marker_labels[k] = lbl

        ctk.CTkFrame(tab_pos, height=2, fg_color="#334155").pack(fill="x", padx=4, pady=6)

        self.roi_labels: Dict[str, ctk.CTkLabel] = {}
        self.roi_live_labels: Dict[str, ctk.CTkLabel] = {}
        for k in ["current_price", "minmax_price", "slot_price"]:
            box = ctk.CTkFrame(tab_pos)
            box.pack(fill="x", padx=4, pady=2)
            top_row = ctk.CTkFrame(box, fg_color="transparent")
            top_row.pack(fill="x", padx=6, pady=(3, 0))
            lbl = ctk.CTkLabel(top_row, text="", anchor="w", font=("Segoe UI", 11, "bold"))
            lbl.pack(side="left", fill="x", expand=True)
            ctk.CTkButton(
                top_row, text="Kéo", width=46, height=22, fg_color="#0D9488", hover_color="#0F766E",
                command=lambda key=k: self._pick_single_roi(key)
            ).pack(side="right")
            live = ctk.CTkLabel(box, text="", anchor="w", text_color="#38BDF8", font=("Consolas", 11, "bold"), height=16)
            live.pack(anchor="w", padx=6, pady=(0, 3))
            self.roi_labels[k] = lbl
            self.roi_live_labels[k] = live

        # Tab 2: Log
        self.log_box = ctk.CTkTextbox(tab_log, font=("Consolas", 11))
        self.log_box.pack(fill="both", expand=True, padx=6, pady=6)

        # --- Bottom 1-line Status ---
        self.status_lbl = ctk.CTkLabel(self, text="Sẵn sàng", anchor="w", font=("Consolas", 11))
        self.status_lbl.pack(fill="x", padx=10, pady=(0, 6))

    def _load_profile_into_ui(self) -> None:
        self.mode_var.set("Mua" if self.profile.mode == "buy" else "Bán")
        min_s = max(2, int(self.profile.timing.min_delay_s))
        max_s = max(min_s + 1, int(self.profile.timing.max_delay_s))
        self.min_delay_entry.delete(0, tk.END)
        self.min_delay_entry.insert(0, str(min_s))
        self.max_delay_entry.delete(0, tk.END)
        self.max_delay_entry.insert(0, str(max_s))
        self._apply_mode_labels()
        self._refresh_coord_labels()

    def _apply_mode_labels(self) -> None:
        self.profile.markers["1"].name = "1. Đăng ký lại"
        self.profile.markers["3"].name = "3. Nút hủy"
        if self.profile.mode == "buy":
            self.profile.markers["2"].name = "2. Mua cầu thủ"
            self.profile.rois["minmax_price"].name = "K2: Giá Max"
        else:
            self.profile.markers["2"].name = "2. Bán cầu thủ"
            self.profile.rois["minmax_price"].name = "K2: Giá Min"
        self.profile.rois["current_price"].name = "K1: Giá đặt"
        self.profile.rois["slot_price"].name = "K3: Vị trí slot"

    def _unfocus_entries_on_click(self, event: tk.Event) -> None:
        w = event.widget
        entries = (
            self.min_delay_entry._entry,
            self.max_delay_entry._entry,
            self.win_min_start_entry._entry,
            self.win_min_end_entry._entry,
        )
        if w not in entries:
            self.focus_set()

    def _on_min_delay_key(self, _event: tk.Event) -> None:
        raw_min = self.min_delay_entry.get().strip()
        if not raw_min:
            return
        min_s = int(raw_min)
        raw_max = self.max_delay_entry.get().strip()
        max_s = int(raw_max) if raw_max else 0
        if max_s < min_s + 2:
            self.max_delay_entry.delete(0, tk.END)
            self.max_delay_entry.insert(0, str(max(2, min_s) + 2))

    def _sync_ui_to_profile(self) -> None:
        self.profile.mode = "buy" if self.mode_var.get() == "Mua" else "sell"
        self.profile.input_mode = "background"
        try:
            min_s = int(self.min_delay_entry.get().strip())
        except ValueError:
            min_s = 3
        try:
            max_s = int(self.max_delay_entry.get().strip())
        except ValueError:
            max_s = 7
        if min_s < 2:
            min_s = 2
        if max_s < min_s + 2:
            max_s = min_s + 2
        self.profile.timing.min_delay_s = min_s
        self.profile.timing.max_delay_s = max_s
        self.min_delay_entry.delete(0, tk.END)
        self.min_delay_entry.insert(0, str(min_s))
        self.max_delay_entry.delete(0, tk.END)
        self.max_delay_entry.insert(0, str(max_s))
        self._apply_mode_labels()
        self._refresh_coord_labels()
        if self.overlay.is_visible:
            self.overlay.redraw()

    def _refresh_coord_labels(self) -> None:
        for k, lbl in self.marker_labels.items():
            m = self.profile.markers[k]
            coord = f"({m.x},{m.y})" if m.is_set else "Chưa đặt"
            lbl.configure(text=f"{m.name}: {coord}")
        for k, lbl in self.roi_labels.items():
            r = self.profile.rois[k]
            box_txt = f"[{r.x},{r.y} {r.w}x{r.h}]" if r.is_set else "Chưa kéo"
            lbl.configure(text=f"{r.name}: {box_txt}")

    def _on_mode_change(self, _value: str) -> None:
        self._sync_ui_to_profile()

    def _auto_detect_game_window(self) -> None:
        exact_match = None
        partial_match = None
        for _hwnd, t in list_windows():
            if t.startswith("TCCN FCO"):
                continue
            low = t.strip().lower()
            if low in {"fc online", "ea sports fc online"}:
                exact_match = t
                break
            if partial_match is None and ("fconline" in low or "fc online" in low) and "auto clicker" not in low:
                partial_match = t

        chosen = exact_match or partial_match
        if chosen:
            self.profile.target_window_title = chosen

    def _on_overlay_dragged(self) -> None:
        self._refresh_coord_labels()
        self.profile_mgr.save(self.profile)

    def _sync_overlay_to_fco(self) -> None:
        """Show markers/boxes ONLY inside the FC ONLINE window when it is visible & active."""
        if not self._overlay_user_enabled or self.engine.is_running or self._picking:
            if self.overlay.is_visible:
                self.overlay.hide()
            return

        has_any = any(m.is_set for m in self.profile.markers.values()) or any(
            r.is_set for r in self.profile.rois.values()
        )
        if not has_any:
            if self.overlay.is_visible:
                self.overlay.hide()
            return

        if not self.profile.target_window_title:
            self._auto_detect_game_window()

        fco_hwnd = find_window_by_title(self.profile.target_window_title)
        if not fco_hwnd or is_window_minimized(fco_hwnd):
            if self.overlay.is_visible:
                self.overlay.hide()
            return

        fg = get_foreground_hwnd()
        my_root = get_root_hwnd(int(self.winfo_id()))
        ov_root = get_root_hwnd(int(self.overlay.win.winfo_id())) if self.overlay.win else 0

        l, t, r, b = get_window_rect(fco_hwnd)
        # Allow overlay when FCO is active, OR when user is adjusting our tool while FCO is actually visible behind it
        if fg not in (fco_hwnd, ov_root):
            if fg != my_root or not is_point_on_window(fco_hwnd, (l + r) // 2, (t + b) // 2):
                if self.overlay.is_visible:
                    self.overlay.hide()
                return

        self.overlay.set_bounds(l, t, r, b)
        if not self.overlay.is_visible:
            self.overlay.show(self.profile)
            self.lift()

    def _pick_single_marker(self, key: str) -> None:
        if self.engine.is_running:
            return
        self._sync_ui_to_profile()
        m = self.profile.markers[key]
        self._picking = True
        if self.overlay.is_visible:
            self.overlay.hide()
        self.iconify()

        def _done(x: int, y: int) -> None:
            self._picking = False
            m.x, m.y = x, y
            m.is_set = True
            self.profile_mgr.save(self.profile)
            self.deiconify()
            self._refresh_coord_labels()
            self._sync_overlay_to_fco()

        def _cancel() -> None:
            self._picking = False
            self.deiconify()
            self._sync_overlay_to_fco()

        SinglePointPicker(
            self, self.screen_w, self.screen_h, m.id, m.name,
            MARKER_COLORS.get(key, "#38BDF8"), on_picked=_done, on_cancel=_cancel
        )

    def _pick_single_roi(self, key: str) -> None:
        if self.engine.is_running:
            return
        self._sync_ui_to_profile()
        roi = self.profile.rois[key]
        self._picking = True
        if self.overlay.is_visible:
            self.overlay.hide()
        self.iconify()

        def _done(x: int, y: int, w: int, h: int) -> None:
            self._picking = False
            roi.x, roi.y, roi.w, roi.h = x, y, w, h
            roi.is_set = True
            self.profile_mgr.save(self.profile)
            self.deiconify()
            self._refresh_coord_labels()
            self._sync_overlay_to_fco()

        def _cancel() -> None:
            self._picking = False
            self.deiconify()
            self._sync_overlay_to_fco()

        SingleRoiPicker(
            self, self.screen_w, self.screen_h, roi.name, roi.color,
            on_picked=_done, on_cancel=_cancel
        )

    def _on_overlay_checkbox(self) -> None:
        self._overlay_user_enabled = self.overlay_var.get()
        self._sync_overlay_to_fco()

    def _toggle_overlay(self) -> None:
        if self.engine.is_running:
            return
        self._overlay_user_enabled = not self._overlay_user_enabled
        self.overlay_var.set(self._overlay_user_enabled)
        self._sync_overlay_to_fco()

    def _validate_ready(self) -> bool:
        for k in ["1", "2", "3"]:
            if not self.profile.markers[k].is_set:
                self.status_lbl.configure(text=f"Thiếu vị trí: {self.profile.markers[k].name}")
                self.append_log(f"Chưa đặt: {self.profile.markers[k].name}")
                return False
        for k in ["current_price", "minmax_price"]:
            if not self.profile.rois[k].is_set:
                self.status_lbl.configure(text=f"Thiếu khung: {self.profile.rois[k].name}")
                self.append_log(f"Chưa kéo: {self.profile.rois[k].name}")
                return False
        return True

    def _toggle_engine(self) -> None:
        if self.engine.is_running:
            self.engine.stop()
            self.status_lbl.configure(text="Đang dừng...")
        else:
            self._sync_ui_to_profile()
            if not self._validate_ready():
                return
            if self.overlay.is_visible:
                self.overlay.hide()

            parity_map = {"Không": "none", "Chẵn": "even", "Lẻ": "odd"}
            parity = parity_map.get(self.parity_var.get(), "none")
            m1, m2 = 0, 59
            if parity in ("even", "odd"):
                try:
                    m1 = max(0, min(59, int(self.win_min_start_entry.get().strip() or "0")))
                    m2 = max(m1, min(60, int(self.win_min_end_entry.get().strip() or "60")))
                except ValueError:
                    m1, m2 = 0, 60
                self.win_min_start_entry.delete(0, tk.END)
                self.win_min_start_entry.insert(0, str(m1))
                self.win_min_end_entry.delete(0, tk.END)
                self.win_min_end_entry.insert(0, str(m2))

            self.start_btn.configure(text="DỪNG (F8)", fg_color="#DC2626", hover_color="#B91C1C")
            self.status_lbl.configure(text=f"Đang canh [{self.profile.mode.upper()}]...")
            self.engine.start(
                self.profile,
                hour_parity=parity,
                win_min_start=m1,
                win_min_end=m2,
            )

    def _on_snapshot(self, snap: ScanSnapshot) -> None:
        self.roi_live_labels["current_price"].configure(text=f"-> {format_bp(snap.current.value)}")
        self.roi_live_labels["minmax_price"].configure(text=f"-> {format_bp(snap.minmax.value)}")
        self.roi_live_labels["slot_price"].configure(text=f"-> {snap.slot_text}")
        mm_lbl = "Max" if self.profile.mode == "buy" else "Min"
        self.status_lbl.configure(
            text=f"Lần {snap.iteration} | Đặt: {format_bp(snap.current.value)} | {mm_lbl}: {format_bp(snap.minmax.value)} | {snap.slot_text}"
        )

    def _on_engine_stopped(self, reason: str) -> None:
        self.vcursor.hide()
        self.start_btn.configure(text="BẮT ĐẦU (F8)", fg_color="#16A34A", hover_color="#15803D")
        self.status_lbl.configure(text=reason)
        self.append_log(reason)

    def _on_virtual_cursor(self, kind: str, x: int, y: int, label: str) -> None:
        if not self.engine.is_running or not self.vcursor_var.get():
            self.vcursor.hide()
            return
        fco_hwnd = find_window_by_title(self.profile.target_window_title)
        if fco_hwnd and not is_point_on_window(fco_hwnd, x, y):
            self.vcursor.hide()
            return
        self.vcursor.show_action(kind, x, y, label)

    def _sync_clock_overlay(self) -> None:
        if not self.clock_var.get() or self._picking:
            self.clock_overlay.hide()
            return
        if not self.profile.target_window_title:
            self._auto_detect_game_window()
        fco_hwnd = find_window_by_title(self.profile.target_window_title)
        if not fco_hwnd or is_window_minimized(fco_hwnd):
            self.clock_overlay.hide()
            return
        l, t, r, b = get_window_rect(fco_hwnd)
        if not is_point_on_window(fco_hwnd, max(l + 10, r - 60), t + 45):
            self.clock_overlay.hide()
            return
        self.clock_overlay.update_clock(r, t, datetime.now().strftime("%H:%M:%S"))

    def append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_box.insert(tk.END, f"[{ts}] {msg}\n")
        self.log_box.see(tk.END)
        self.status_lbl.configure(text=msg)

    def _poll_hotkeys(self) -> None:
        f8 = is_key_pressed(VK_F8)
        if f8 and not self._f8_down:
            self._toggle_engine()
        self._f8_down = f8

        f9 = is_key_pressed(VK_F9)
        if f9 and not self._f9_down:
            self._toggle_overlay()
        self._f9_down = f9

        self._sync_overlay_to_fco()
        self._sync_clock_overlay()
        self.after(100, self._poll_hotkeys)

    def _apply_window_icon(self) -> None:
        try:
            base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
            ico = base / "assets" / "logo.ico"
            if not ico.exists():
                return
            self.iconbitmap(str(ico))
            self.update_idletasks()
            root_hwnd = get_root_hwnd(int(self.winfo_id()))
            if root_hwnd:
                u32 = ctypes.windll.user32
                IMAGE_ICON = 1
                LR_LOADFROMFILE = 0x0010
                WM_SETICON = 0x0080
                cx_big = u32.GetSystemMetrics(11)   # SM_CXICON
                cy_big = u32.GetSystemMetrics(12)   # SM_CYICON
                cx_sm = u32.GetSystemMetrics(49)    # SM_CXSMICON
                cy_sm = u32.GetSystemMetrics(50)    # SM_CYSMICON
                h_big = u32.LoadImageW(None, str(ico), IMAGE_ICON, cx_big, cy_big, LR_LOADFROMFILE)
                h_sm = u32.LoadImageW(None, str(ico), IMAGE_ICON, cx_sm, cy_sm, LR_LOADFROMFILE)
                if h_big:
                    u32.SendMessageW(root_hwnd, WM_SETICON, 1, h_big)
                if h_sm:
                    u32.SendMessageW(root_hwnd, WM_SETICON, 0, h_sm)
        except Exception:
            pass

    def _on_update_found(self, info: ReleaseInfo) -> None:
        if not getattr(sys, "frozen", False) or not info.exe_url:
            self.append_log(f"Có bản mới {info.version} ({info.release_url})")
            return

        self.append_log(f"Đang tự động tải bản {info.version}...")

        def _bg_download() -> None:
            try:
                new_exe = download_update(info)
                if new_exe is not None:
                    self.after(0, self._finish_silent_update, new_exe)
            except Exception as exc:
                self.after(0, self.append_log, f"Lỗi cập nhật: {exc}")

        threading.Thread(target=_bg_download, daemon=True).start()

    def _finish_silent_update(self, new_exe: Path) -> None:
        try:
            if launch_update_script(new_exe):
                self._on_close()
        except Exception as exc:
            self.append_log(f"Lỗi cập nhật: {exc}")

    def _on_close(self) -> None:
        self._sync_ui_to_profile()
        self.profile_mgr.save(self.profile)
        self.engine.stop()
        self.overlay.destroy()
        self.vcursor.destroy()
        self.clock_overlay.destroy()
        self.destroy()
