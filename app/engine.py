from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

import numpy as np

from .config import AppProfile
from .vision import OcrResult, ScreenVision, format_bp
from .win_input import (
    beep,
    bg_click,
    bg_hover,
    click_at,
    find_window_by_title,
    move_mouse,
    window_from_point,
)


@dataclass
class ScanSnapshot:
    iteration: int
    current: OcrResult
    minmax: OcrResult
    slot_text: str
    triggered: bool
    reason: str = ""
    elapsed_ms: float = 0.0


class SnipeEngine:
    """
    Loop:
    1. Hover & Click '1. Đăng ký lại'
    2. Wait for popup
    3. Read K1 (Giá đặt), K2 (Giá Max/Min), K3 (Vị trí slot)
    4. Only when Giá Max/Min != Giá đặt:
       -> Click center of K2 (to set new Max/Min price)
       -> Click '2. Mua/Bán cầu thủ'
       -> Beep & STOP to secure the slot
    5. Otherwise -> Click '3. Nút hủy' and repeat
    """

    def __init__(
        self,
        vision: ScreenVision,
        on_log: Callable[[str], None],
        on_snapshot: Callable[[ScanSnapshot], None],
        on_stopped: Callable[[str], None],
        on_cursor: Optional[Callable[[str, int, int, str], None]] = None,
    ) -> None:
        self.vision = vision
        self.on_log = on_log
        self.on_snapshot = on_snapshot
        self.on_stopped = on_stopped
        self.on_cursor = on_cursor

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self.end_time: Optional[float] = None
        self._hour_parity: str = "none"  # "none" | "even" | "odd"
        self._win_min_start: int = 0
        self._win_min_end: int = 59

    @property
    def is_running(self) -> bool:
        return self._running

    def start(
        self,
        profile: AppProfile,
        end_timestamp: Optional[float] = None,
        hour_parity: str = "none",
        win_min_start: int = 0,
        win_min_end: int = 59,
    ) -> None:
        if self._running:
            return
        self._stop_event.clear()
        self._running = True
        self._hour_parity = hour_parity
        self._win_min_start = win_min_start
        self._win_min_end = win_min_end
        if end_timestamp is not None:
            self.end_time = end_timestamp
        else:
            mins = max(1, min(30, int(profile.timing.max_duration_min)))
            self.end_time = time.time() + mins * 60
        self._thread = threading.Thread(target=self._run_loop, args=(profile,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _sleep_ms(self, ms: int) -> bool:
        if ms <= 0:
            return not self._stop_event.is_set()
        end = time.perf_counter() + (ms / 1000.0)
        while time.perf_counter() < end:
            if self._stop_event.is_set():
                return False
            time.sleep(min(0.015, max(0.001, end - time.perf_counter())))
        return not self._stop_event.is_set()

    def _wait_for_popup(self, profile: AppProfile) -> tuple[bool, bool]:
        """Wait for bright popup as fast as possible, allowing lag/fade-in to settle."""
        timing = profile.timing
        if not timing.use_smart_popup_wait:
            return self._sleep_ms(timing.popup_wait_ms), True

        if not self._sleep_ms(80):
            return False, False

        roi = profile.rois["minmax_price"]
        timeout_ms = max(timing.popup_timeout_ms, 1500)
        deadline = time.perf_counter() + (timeout_ms / 1000.0)
        while time.perf_counter() < deadline:
            if self._stop_event.is_set():
                return False, False
            crop = self.vision.capture_region(roi.x, roi.y, roi.w, roi.h)
            if float(np.mean(crop)) > 145.0:
                return self._sleep_ms(140), True
            time.sleep(0.02)

        return (not self._stop_event.is_set()), False

    def _close_popup_and_wait(self, hwnd: int, m_cancel, roi_mm) -> bool:
        """Click Hủy and wait until the modal actually closes (retries once if game lagged)."""
        self._do_click(hwnd, m_cancel.x, m_cancel.y, "Hủy")
        retried = False
        for idx in range(18):
            if not self._sleep_ms(60):
                return False
            check_crop = self.vision.capture_region(roi_mm.x, roi_mm.y, roi_mm.w, roi_mm.h)
            if float(np.mean(check_crop)) < 130.0:
                return self._sleep_ms(80)
            if idx == 8 and not retried:
                retried = True
                self._do_click(hwnd, m_cancel.x, m_cancel.y, "Hủy")
        return not self._stop_event.is_set()

    def _resolve_hwnd(self, profile: AppProfile) -> int:
        if profile.input_mode != "background":
            return 0
        hwnd = find_window_by_title(profile.target_window_title)
        if not hwnd:
            m1 = profile.markers["1"]
            hwnd = window_from_point(m1.x, m1.y)
        return hwnd

    def _do_hover(self, hwnd: int, x: int, y: int, label: str = "") -> None:
        if self.on_cursor and label:
            self.on_cursor("hover", x, y, label)
        if hwnd:
            bg_hover(hwnd, x, y)
        else:
            move_mouse(x, y)

    def _do_click(self, hwnd: int, x: int, y: int, label: str = "") -> None:
        if self.on_cursor:
            self.on_cursor("click", x, y, label)
        if hwnd:
            bg_click(hwnd, x, y)
        else:
            click_at(x, y)

    def _is_in_time_window(self) -> bool:
        if self._hour_parity not in ("even", "odd"):
            return True
        now = datetime.now()
        hour_ok = (now.hour % 2 == 0) if self._hour_parity == "even" else (now.hour % 2 == 1)
        m_end = 59 if self._win_min_end >= 60 else self._win_min_end
        min_ok = self._win_min_start <= now.minute <= m_end
        return hour_ok and min_ok

    @staticmethod
    def _rand_ms(base_ms: int, min_ratio: float = 0.85, max_ratio: float = 1.35) -> int:
        return max(20, int(base_ms * random.uniform(min_ratio, max_ratio)))

    def _run_loop(self, profile: AppProfile) -> None:
        hwnd = self._resolve_hwnd(profile)
        self.vision.start_window_capture(hwnd)
        if hwnd:
            self._sleep_ms(220)
        mode_vn = "MUA" if profile.mode == "buy" else "BÁN"
        self.on_log(f"Bắt đầu [{mode_vn}]")
        iteration = 0
        baseline_minmax: Optional[float] = None
        initial_cur: Optional[OcrResult] = None
        stop_reason = "Đã dừng."

        try:
            m_relist = profile.markers["1"]
            m_action = profile.markers["2"]
            m_cancel = profile.markers["3"]

            roi_cur = profile.rois["current_price"]
            roi_mm = profile.rois["minmax_price"]
            roi_slot = profile.rois["slot_price"]

            mm_click_x = roi_mm.x + roi_mm.w // 2
            mm_click_y = roi_mm.y + roi_mm.h // 2

            mode_label = "Max" if profile.mode == "buy" else "Min"
            waiting_window_logged = False

            while not self._stop_event.is_set():
                if self.end_time is not None and time.time() >= self.end_time:
                    stop_reason = "Hết thời gian an toàn (30p)."
                    break

                if not self._is_in_time_window():
                    if not waiting_window_logged:
                        p_lbl = "Chẵn" if self._hour_parity == "even" else "Lẻ"
                        self.on_log(f"Đợi giờ {p_lbl} ({self._win_min_start:02d}-{self._win_min_end:02d}p)...")
                        waiting_window_logged = True
                    if not self._sleep_ms(900):
                        break
                    continue
                waiting_window_logged = False

                iteration += 1
                t0 = time.perf_counter()

                # Read K1 (Giá đặt) only until we have a valid initial value
                if initial_cur is None:
                    pre_cur = self.vision.read_price(
                        self.vision.capture_region(roi_cur.x, roi_cur.y, roi_cur.w, roi_cur.h)
                    )
                    if pre_cur.value is not None:
                        initial_cur = pre_cur
                        self.on_snapshot(
                            ScanSnapshot(
                                iteration=iteration,
                                current=initial_cur,
                                minmax=OcrResult("", None, False),
                                slot_text="-",
                                triggered=False,
                            )
                        )

                # 1. Nudge mouse on player row so UI always fires fresh hover, then click "Đăng ký lại"
                self._do_hover(hwnd, max(0, m_relist.x - 30), m_relist.y)
                if not self._sleep_ms(30):
                    break
                self._do_hover(hwnd, m_relist.x, m_relist.y, "Hover")
                if not self._sleep_ms(random.randint(130, 175)):
                    break
                self._do_click(hwnd, m_relist.x, m_relist.y, "ĐK lại")

                # 2. Wait for popup; if missed once, nudge & click Đăng ký lại once more immediately
                ok, popup_open = self._wait_for_popup(profile)
                if not ok:
                    break
                if not popup_open:
                    self._do_hover(hwnd, max(0, m_relist.x - 30), m_relist.y)
                    if not self._sleep_ms(30):
                        break
                    self._do_hover(hwnd, m_relist.x, m_relist.y, "Hover")
                    if not self._sleep_ms(160):
                        break
                    self._do_click(hwnd, m_relist.x, m_relist.y, "ĐK lại")
                    ok, popup_open = self._wait_for_popup(profile)
                    if not ok:
                        break
                if not popup_open:
                    self.on_snapshot(
                        ScanSnapshot(
                            iteration=iteration,
                            current=initial_cur or OcrResult("", None, False),
                            minmax=OcrResult("", None, False),
                            slot_text="-",
                            triggered=False,
                        )
                    )
                    self.on_log(f"#{iteration}: Chưa đọc đủ")
                    if not self._sleep_ms(350):
                        break
                    continue

                # 3. Fast OCR K2 first; only capture K3 crop (1ms) without running slow K3 OCR yet
                res_cur = initial_cur or OcrResult("", None, False)
                res_mm = OcrResult("", None, False)
                slot_crop: Optional[np.ndarray] = None
                slot_text = "Vị trí #1"

                for attempt in range(6):
                    if self._stop_event.is_set():
                        break
                    if initial_cur is None:
                        post_cur = self.vision.read_price(
                            self.vision.capture_region(roi_cur.x, roi_cur.y, roi_cur.w, roi_cur.h)
                        )
                        if post_cur.value is not None:
                            initial_cur = post_cur
                            res_cur = post_cur
                    res_mm = self.vision.read_price(
                        self.vision.capture_region(roi_mm.x, roi_mm.y, roi_mm.w, roi_mm.h)
                    )
                    if res_mm.value is not None:
                        if roi_slot.is_set:
                            sc = self.vision.capture_region(roi_slot.x, roi_slot.y, roi_slot.w, roi_slot.h)
                            if float(np.mean(sc)) > 140.0:
                                slot_crop = sc
                                break
                        else:
                            break
                    if attempt < 5 and not self._sleep_ms(120):
                        break

                if self._stop_event.is_set():
                    break

                # Ensure K2 (Giá Max/Min) was read before deciding
                if res_mm.value is None:
                    self.on_snapshot(
                        ScanSnapshot(
                            iteration=iteration,
                            current=res_cur,
                            minmax=res_mm,
                            slot_text="-",
                            triggered=False,
                            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        )
                    )
                    self.on_log(f"#{iteration}: Chưa đọc đủ")
                    if not self._close_popup_and_wait(hwnd, m_cancel, roi_mm):
                        break
                    min_ms = max(2000, int(profile.timing.min_delay_s * 1000))
                    max_ms = max(min_ms + 2000, int(profile.timing.max_delay_s * 1000))
                    if not self._sleep_ms(random.randint(min_ms, max_ms)):
                        break
                    continue

                # 4. Baseline tracking with 2-read confirmation (100ms apart) to prevent lag/fade glitches
                if baseline_minmax is None:
                    if not self._sleep_ms(100):
                        break
                    confirm_base = self.vision.read_price(
                        self.vision.capture_region(roi_mm.x, roi_mm.y, roi_mm.w, roi_mm.h)
                    )
                    if confirm_base.value != res_mm.value:
                        self.on_log(f"#{iteration}: Chưa đọc ổn định, thử lại...")
                        if not self._close_popup_and_wait(hwnd, m_cancel, roi_mm):
                            break
                        if not self._sleep_ms(500):
                            break
                        continue
                    baseline_minmax = res_mm.value
                    self.on_log(f"Mốc {mode_label} ban đầu: {format_bp(baseline_minmax)}")

                triggered = res_mm.value != baseline_minmax
                if triggered:
                    # Re-read after 120ms (and a 3rd time if inconsistent) so lag/fade-in frames never false-trigger
                    if not self._sleep_ms(120):
                        break
                    confirm_mm = self.vision.read_price(
                        self.vision.capture_region(roi_mm.x, roi_mm.y, roi_mm.w, roi_mm.h)
                    )
                    if confirm_mm.value == res_mm.value and confirm_mm.value is not None:
                        triggered = confirm_mm.value != baseline_minmax
                    else:
                        if not self._sleep_ms(120):
                            break
                        confirm_mm2 = self.vision.read_price(
                            self.vision.capture_region(roi_mm.x, roi_mm.y, roi_mm.w, roi_mm.h)
                        )
                        if confirm_mm2.value is not None and confirm_mm2.value == confirm_mm.value:
                            res_mm = confirm_mm2
                            triggered = res_mm.value != baseline_minmax
                        elif confirm_mm2.value == baseline_minmax:
                            res_mm = confirm_mm2
                            triggered = False
                        else:
                            # Still unstable due to lag; cancel safely instead of false-sniping
                            self.on_log(f"#{iteration}: Giá chưa ổn định do lag, bỏ qua...")
                            if not self._close_popup_and_wait(hwnd, m_cancel, roi_mm):
                                break
                            if not self._sleep_ms(500):
                                break
                            continue

                if triggered:
                    # Click K2 to set new price, wait for UI, then click Mua/Bán
                    act_lbl = "Mua!" if profile.mode == "buy" else "Bán!"
                    self._do_click(hwnd, mm_click_x, mm_click_y, f"Set {mode_label}")
                    if not self._sleep_ms(random.randint(110, 140)):
                        break
                    self._do_click(hwnd, m_action.x, m_action.y, act_lbl)

                    # Wait until popup closes back to outer DS của bạn screen (retry click once if still open)
                    for retry in range(2):
                        closed = False
                        for _ in range(12):
                            if self._stop_event.is_set():
                                break
                            if not self._sleep_ms(60):
                                break
                            check_crop = self.vision.capture_region(roi_mm.x, roi_mm.y, roi_mm.w, roi_mm.h)
                            if float(np.mean(check_crop)) < 130.0:
                                closed = True
                                break
                        if closed or retry == 1 or self._stop_event.is_set():
                            break
                        self._do_click(hwnd, m_action.x, m_action.y, act_lbl)

                    # Re-check K1 (Giá đặt) on the outer screen before marking done
                    self._sleep_ms(150)
                    final_cur = self.vision.read_price(
                        self.vision.capture_region(roi_cur.x, roi_cur.y, roi_cur.w, roi_cur.h)
                    )
                    if final_cur.value is not None:
                        res_cur = final_cur

                    beep(1250, 260)

                    if slot_crop is not None:
                        _pos, slot_text = self.vision.read_slot_position(slot_crop, res_mm.value)
                    reason = (
                        f"{mode_label} nhảy {format_bp(baseline_minmax)} -> {format_bp(res_mm.value)} "
                        f"| Đặt: {format_bp(res_cur.value)} | {slot_text}"
                    )
                    self.on_snapshot(
                        ScanSnapshot(
                            iteration=iteration,
                            current=res_cur,
                            minmax=res_mm,
                            slot_text=slot_text,
                            triggered=True,
                            reason=reason,
                            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        )
                    )
                    self.on_log(f"KHỚP #{iteration}: {reason}")
                    stop_reason = f"Hoàn tất: {reason}"
                    break
                else:
                    # Click Hủy and wait until the modal closes cleanly before reading K1 or looping
                    wait_start = time.perf_counter()
                    if not self._close_popup_and_wait(hwnd, m_cancel, roi_mm):
                        break
                    if slot_crop is not None:
                        _pos, slot_text = self.vision.read_slot_position(slot_crop, res_mm.value)

                    outer_cur = self.vision.read_price(
                        self.vision.capture_region(roi_cur.x, roi_cur.y, roi_cur.w, roi_cur.h)
                    )
                    if outer_cur.value is not None:
                        initial_cur = outer_cur
                        res_cur = outer_cur

                    self.on_snapshot(
                        ScanSnapshot(
                            iteration=iteration,
                            current=res_cur,
                            minmax=res_mm,
                            slot_text=slot_text,
                            triggered=False,
                            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        )
                    )
                    self.on_log(
                        f"#{iteration}: Đặt {format_bp(res_cur.value)} | {mode_label} {format_bp(res_mm.value)} | {slot_text}"
                    )
                    min_ms = max(2000, int(profile.timing.min_delay_s * 1000))
                    max_ms = max(min_ms + 2000, int(profile.timing.max_delay_s * 1000))
                    target_wait_ms = random.randint(min_ms, max_ms)
                    elapsed_wait_ms = int((time.perf_counter() - wait_start) * 1000)
                    rem_ms = max(100, target_wait_ms - elapsed_wait_ms)
                    if not self._sleep_ms(rem_ms):
                        break
        except Exception as exc:
            stop_reason = f"Lỗi: {exc}"
            self.on_log(stop_reason)
        finally:
            self.vision.stop_window_capture()
            self._running = False
            self.end_time = None
            self.on_stopped(stop_reason)
