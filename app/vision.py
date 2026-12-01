from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Optional

import cv2
import mss
import numpy as np
import win32gui
from rapidocr_onnxruntime import RapidOCR
from windows_capture import Frame, InternalCaptureControl, WindowsCapture

from .win_input import is_point_on_window

_PRICE_PATTERN = re.compile(r"(\d+(?:[.,]\d+)?)\s*([KMBT])?", re.IGNORECASE)


@dataclass
class OcrResult:
    raw_text: str
    value: Optional[float]
    is_empty_dash: bool = False


def parse_fco_price(text: str) -> OcrResult:
    """
    Extract pure numeric value, ignoring K/M/B/T suffixes:
    '13.2M' -> 13.2
    '13.2'  -> 13.2
    '9.8M'  -> 9.8
    '12,000,000' -> 12000000.0
    '-' -> None (is_empty_dash=True)
    """
    cleaned = text.strip()
    if not cleaned:
        return OcrResult(raw_text="", value=None, is_empty_dash=False)

    if cleaned in {"-", "—", "–", "_"}:
        return OcrResult(raw_text=cleaned, value=None, is_empty_dash=True)

    # Ignore pure non-numeric words (e.g. "lần") unless they contain at least one digit
    if not any(ch.isdigit() for ch in cleaned):
        return OcrResult(raw_text=cleaned, value=None, is_empty_dash=False)

    # Normalize common OCR confusions only when digits are present
    norm = cleaned.upper().replace(" ", "")
    norm = norm.replace("O", "0").replace("I", "1")

    # Strip K/M/B/T unit letters completely — only care about the number
    norm_num = re.sub(r"[KMBT]", "", norm)

    # Case 1: Thousand-separated integer (e.g. 12,000,000 or 12.000.000)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", norm_num):
        digits_only = re.sub(r"[^\d]", "", norm_num)
        try:
            return OcrResult(raw_text=cleaned, value=float(int(digits_only)), is_empty_dash=False)
        except ValueError:
            pass

    # Case 2: Decimal or integer number (e.g. 13.2, 9.8, 12, 6)
    num_match = re.search(r"\d+(?:[.,]\d+)?", norm_num)
    if num_match:
        num_str = num_match.group(0).replace(",", ".")
        try:
            return OcrResult(raw_text=cleaned, value=float(num_str), is_empty_dash=False)
        except ValueError:
            pass

    return OcrResult(raw_text=cleaned, value=None, is_empty_dash=False)


def format_bp(value: Optional[float]) -> str:
    if value is None:
        return "-"
    if float(value).is_integer():
        iv = int(value)
        return f"{iv:,}" if iv >= 10000 else str(iv)
    return f"{value:.2f}".rstrip("0").rstrip(".")


class WindowCaptureSession:
    """
    Uses Windows Graphics Capture (WGC) to capture a specific HWND continuously
    without PrintWindow flicker, even when covered by other windows (not minimized).
    """

    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd
        self._lock = threading.Lock()
        self._latest_bgr: Optional[np.ndarray] = None
        self._control = None
        self._active = False

        if not hwnd:
            return
        try:
            cap = WindowsCapture(
                cursor_capture=False,
                draw_border=False,
                window_hwnd=hwnd,
            )

            @cap.event
            def on_frame_arrived(frame: Frame, _ctrl: InternalCaptureControl) -> None:
                bgr = frame.convert_to_bgr().frame_buffer
                with self._lock:
                    self._latest_bgr = bgr.copy()

            @cap.event
            def on_closed() -> None:
                self._active = False

            self._control = cap.start_free_threaded()
            self._active = True
        except Exception:
            self._active = False

    def crop_screen_region(self, screen_x: int, screen_y: int, w: int, h: int) -> Optional[np.ndarray]:
        if not self._active or not self.hwnd:
            return None
        with self._lock:
            frame = self._latest_bgr
        if frame is None:
            return None
        try:
            wl, wt, wr, wb = win32gui.GetWindowRect(self.hwnd)
            fh, fw = frame.shape[:2]
            # Compensate for invisible DWM shadow border on left/bottom if WGC excludes it
            shadow_x = max(0, ((wr - wl) - fw) // 2)
            rx = max(0, int(screen_x - (wl + shadow_x)))
            ry = max(0, int(screen_y - wt))
            if rx >= fw or ry >= fh:
                return None
            return frame[ry : min(fh, ry + h), rx : min(fw, rx + w)].copy()
        except Exception:
            return None

    def stop(self) -> None:
        self._active = False
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:
                pass
            self._control = None


class ScreenVision:
    """Fast screen region capture and OCR optimized for FC Online UI."""

    def __init__(self) -> None:
        self._ocr = RapidOCR()
        self._wgc: Optional[WindowCaptureSession] = None

    def start_window_capture(self, hwnd: int) -> None:
        self.stop_window_capture()
        if hwnd:
            self._wgc = WindowCaptureSession(hwnd)

    def stop_window_capture(self) -> None:
        if self._wgc is not None:
            self._wgc.stop()
            self._wgc = None

    def capture_region(self, x: int, y: int, w: int, h: int) -> np.ndarray:
        """Use mss when game region is visible on screen; fall back to WGC only when covered by another app."""
        w = max(4, int(w))
        h = max(4, int(h))
        if self._wgc is not None and self._wgc.hwnd:
            cx, cy = int(x + w // 2), int(y + h // 2)
            if not is_point_on_window(self._wgc.hwnd, cx, cy):
                wgc_crop = self._wgc.crop_screen_region(x, y, w, h)
                if wgc_crop is not None and wgc_crop.size > 0 and float(np.mean(wgc_crop)) > 2.0:
                    return wgc_crop

        monitor = {"left": int(x), "top": int(y), "width": w, "height": h}
        with mss.mss() as sct:
            shot = sct.grab(monitor)
            frame = np.array(shot, dtype=np.uint8)
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

    def sample_pixel_rgb(self, x: int, y: int) -> tuple[int, int, int]:
        """Sample a single pixel (R, G, B) at screen coordinate (x, y)."""
        img = self.capture_region(x, y, 2, 2)
        b, g, r = img[0, 0]
        return int(r), int(g), int(b)

    @staticmethod
    def preprocess_for_ocr(bgr_img: np.ndarray) -> np.ndarray:
        """Upscale and enhance contrast for small UI numbers (supports both light & dark backgrounds)."""
        gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
        if float(np.median(gray)) < 120.0:
            base = 255 - np.max(bgr_img, axis=2)
        else:
            base = np.min(bgr_img, axis=2)
        upscaled = cv2.resize(base, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
        bg = int(np.percentile(upscaled, 85))
        padded = cv2.copyMakeBorder(upscaled, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=bg)
        return cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR)

    def read_price(self, bgr_img: np.ndarray) -> OcrResult:
        """Run RapidOCR on a cropped ROI image and parse FC Online price."""
        proc = self.preprocess_for_ocr(bgr_img)
        result, _ = self._ocr(proc)
        if not result:
            # Fallback for single-digit crops (e.g. '1'..'9' in Số lượng mua)
            min_ch = np.min(bgr_img, axis=2)
            bg = int(np.percentile(min_ch, 85))
            ys, xs = np.where(min_ch < max(0, bg - 35))
            if len(xs) >= 8:
                tight = min_ch[max(0, ys.min() - 3) : ys.max() + 4, max(0, xs.min() - 4) : xs.max() + 5]
                up = cv2.resize(tight, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
                pad = cv2.copyMakeBorder(up, 8, 8, 12, 12, cv2.BORDER_CONSTANT, value=bg)
                rec_res, _ = self._ocr.text_recognizer([cv2.cvtColor(pad, cv2.COLOR_GRAY2BGR)])
                if rec_res and rec_res[0][0]:
                    return parse_fco_price(str(rec_res[0][0]))
            return OcrResult(raw_text="-", value=None, is_empty_dash=True)

        # Pick the highest-confidence numeric detection instead of concatenating boxes
        best_res: Optional[OcrResult] = None
        best_conf = -1.0
        for item in result:
            if len(item) < 3 or not item[1]:
                continue
            conf = float(item[2])
            parsed = parse_fco_price(str(item[1]))
            if parsed.value is not None and conf > best_conf:
                best_conf = conf
                best_res = parsed

        if best_res is not None and best_conf >= 0.55:
            return best_res
        if best_res is not None:
            return OcrResult(raw_text=best_res.raw_text, value=None, is_empty_dash=False)
        return OcrResult(raw_text="", value=None, is_empty_dash=False)

    def read_slot_position(self, bgr_img: np.ndarray, target_price: Optional[int]) -> tuple[Optional[int], str]:
        """
        Parse K3 order-book region (even if it includes headers like 'Đang bán | Giá | Số lượng mua')
        and return (slot_pos, 'Vị trí #N').
        """
        proc = self.preprocess_for_ocr(bgr_img)
        result, _ = self._ocr(proc)
        if not result:
            # Try single-digit fallback (when K3 is dragged tightly on a single qty cell)
            res = self.read_price(bgr_img)
            if res.value is not None and 0 < res.value < 10000:
                pos = int(res.value) + 1
                return pos, f"Vị trí #{pos}"
            return 1, "Vị trí #1"

        header_words = {"dang", "đang", "ban", "bán", "gia", "giá", "so", "số", "luong", "lượng", "mua"}
        items: list[tuple[float, float, str]] = []
        for item in result:
            if len(item) < 2 or not item[1]:
                continue
            box, text = item[0], str(item[1]).strip()
            low = text.lower()
            if any(hw in low for hw in header_words) and not any(ch.isdigit() for ch in text):
                continue
            yc = sum(pt[1] for pt in box) / 4.0
            xc = sum(pt[0] for pt in box) / 4.0
            items.append((yc, xc, text))

        if not items:
            return 1, "Vị trí #1"

        # Group items by row Y
        items.sort(key=lambda t: t[0])
        rows: list[list[tuple[float, float, str]]] = []
        for it in items:
            if not rows or abs(it[0] - rows[-1][0][0]) > 24:
                rows.append([it])
            else:
                rows[-1].append(it)

        # Look for a row matching target_price (e.g. 13.2M | 6)
        proc_h, proc_w = proc.shape[:2]
        for row in rows:
            row.sort(key=lambda t: t[1])
            parsed = [parse_fco_price(t[2]) for t in row]
            has_target = target_price is not None and any(p.value == target_price for p in parsed)
            if has_target:
                for p in parsed:
                    if p.value is not None and p.value != target_price and 0 < p.value < 10000:
                        pos = int(p.value) + 1
                        return pos, f"Vị trí #{pos}"
                # Single digit (1..9) on the right of target_price may be skipped by det -> crop & recognize
                row_y = int(row[0][0])
                price_x = max(t[1] for t, p in zip(row, parsed) if p.value == target_price)
                y1, y2 = max(0, row_y - 26), min(proc_h, row_y + 26)
                x1 = min(proc_w - 1, int(price_x + 40))
                if x1 < proc_w - 10:
                    qty_crop = proc[y1:y2, x1:proc_w]
                    qty_gray = cv2.cvtColor(qty_crop, cv2.COLOR_BGR2GRAY)
                    bg = int(np.percentile(qty_gray, 85))
                    ys, xs = np.where(qty_gray < max(0, bg - 35))
                    if len(xs) >= 8:
                        tight = qty_gray[max(0, ys.min() - 4) : ys.max() + 5, max(0, xs.min() - 6) : xs.max() + 7]
                        pad = cv2.copyMakeBorder(tight, 8, 8, 12, 12, cv2.BORDER_CONSTANT, value=bg)
                        rec_res, _ = self._ocr.text_recognizer([cv2.cvtColor(pad, cv2.COLOR_GRAY2BGR)])
                        if rec_res and rec_res[0][0]:
                            p_qty = parse_fco_price(str(rec_res[0][0]))
                            if p_qty.value is not None and 0 < p_qty.value < 10000:
                                pos = int(p_qty.value) + 1
                                return pos, f"Vị trí #{pos}"
                return 1, "Vị trí #1"

        # If target_price was provided but no row matched it, nobody has placed at that price yet -> Vị trí #1
        if target_price is not None:
            return 1, "Vị trí #1"

        # Fallback only when target_price is unknown: take the last small integer (<10000)
        for row in reversed(rows):
            row.sort(key=lambda t: t[1])
            for t in reversed(row):
                p = parse_fco_price(t[2])
                if p.value is not None and 0 < p.value < 10000:
                    pos = int(p.value) + 1
                    return pos, f"Vị trí #{pos}"

        return 1, "Vị trí #1"
