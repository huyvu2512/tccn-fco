<div align="center">

<img src="assets/logo.png" alt="TCCN FCO Logo" width="96">

# TCCN FCO

**Công cụ hỗ trợ canh mua / bán slot cầu thủ FC Online kết hợp OCR màn hình & Auto Click chạy ngầm**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![Version](https://img.shields.io/badge/Version-1.0.0-2ea44f)](https://github.com/huyvu2512/tccn-fco/releases/tag/v1.0.0)
[![OCR](https://img.shields.io/badge/OCR-RapidOCR%20ONNX-orange)](https://github.com/RapidAI/RapidOCR)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](./LICENSE)

[![Stars](https://img.shields.io/github/stars/huyvu2512/tccn-fco?style=flat-square&label=Stars&color=FFCC00)](https://github.com/huyvu2512/tccn-fco/stargazers)
[![Forks](https://img.shields.io/github/forks/huyvu2512/tccn-fco?style=flat-square&label=Forks&color=6e7681)](https://github.com/huyvu2512/tccn-fco/forks)
[![Issues](https://img.shields.io/github/issues/huyvu2512/tccn-fco?style=flat-square&label=Issues&color=f85149)](https://github.com/huyvu2512/tccn-fco/issues)
[![Last Commit](https://img.shields.io/github/last-commit/huyvu2512/tccn-fco?style=flat-square&label=Last%20Commit&color=3fb950)](https://github.com/huyvu2512/tccn-fco/commits/main)
![Visitors](https://visitor-badge.laobi.icu/badge?page_id=huyvu2512.tccn-fco&left_text=Visitors&left_color=6e7681&right_color=0284C7)

[Tải Bản .EXE (Mới Nhất)](https://github.com/huyvu2512/tccn-fco/releases/latest/download/TCCN-FCO-Auto.exe) · [Releases](https://github.com/huyvu2512/tccn-fco/releases) · [Báo Lỗi](https://github.com/huyvu2512/tccn-fco/issues)

</div>

---

## Giới thiệu

**TCCN FCO** là công cụ desktop viết bằng Python (CustomTkinter + OpenCV + RapidOCR + Windows Graphics Capture) hỗ trợ theo dõi giá thị trường chuyển nhượng (TTCN) trong **FC Online** và tự động đặt lệnh Mua/Bán khi biên độ giá Max/Min vừa reset. Sản phẩm được phát triển bởi Huy Vũ ([@huyvu2512](https://github.com/huyvu2512)).

---

## Tính năng chính

- **Giao diện tối giản, luôn nổi (`Topmost`)** - Gọn nhẹ ở góc màn hình, chia 2 tab (`Vị trí & Khung` và `Log`), không che khuất cửa sổ game.
- **Đặt nút & kéo khung trực tiếp trên màn hình** - Chọn riêng từng nút bấm (`1. Đăng ký lại`, `2. Mua/Bán cầu thủ`, `3. Nút hủy`) và kéo từng khung quét (`K1: Giá đặt`, `K2: Giá Max/Min`, `K3: Vị trí slot`).
- **Overlay trong suốt bám theo cửa sổ game** - Các nút số và khung quét chỉ hiển thị bên trong cửa sổ `FC ONLINE`, tự động ẩn khi chuyển sang ứng dụng khác và có ô tick bật/tắt nhanh.
- **Canh theo mốc Max/Min ban đầu** - Ghi nhớ mốc giá Max/Min ban đầu và tự động kích hoạt dù giá **tăng hay giảm**; ưu tiên click `K2` set giá mới + bấm `Mua/Bán` trước, rồi mới quét `K3` tính vị trí slot (`Vị trí #...`) để đạt tốc độ phản ứng nhanh nhất.
- **Xác nhận hoàn tất an toàn** - Chờ popup đóng về màn hình `DS của bạn` (tự bấm lại nếu chưa đóng) và quét lại `K1 (Giá đặt)` bên ngoài trước khi báo hoàn tất.
- **Chạy ẩn không chiếm chuột & đọc ngầm** - Gửi sự kiện hover/click qua `PostMessage` (kèm nhích chuột chống kẹt hover) và kết hợp `Windows Graphics Capture (WGC)` + `mss` để hoạt động ngay cả khi mở cửa sổ khác đè lên game.
- **Tốc độ nghỉ ngẫu nhiên an toàn** - Tùy chỉnh khoảng nghỉ giữa các vòng (`≥ 2s`, khoảng cách tối thiểu `min + 2s`).
- **Tự động kiểm tra cập nhật** - Tự nhận biết phiên bản mới từ GitHub Releases và hỗ trợ tải, cập nhật trực tiếp.

---

## Phím tắt & Nút điều khiển

| Thành phần | Chức năng | Ghi chú |
| :--- | :--- | :--- |
| **F8** | Bắt đầu / Dừng vòng lặp | Phím tắt toàn cục |
| **F9** | Ẩn / Hiện Overlay trên game | Đồng bộ với ô tick `Khung` |
| **Mua / Bán** | Chuyển chế độ canh `Giá Max` (Mua) hoặc `Giá Min` (Bán) | Tự đổi nhãn nút & khung tương ứng |
| **Nghỉ giữa vòng (s)** | Khoảng thời gian random nghỉ sau mỗi vòng | Chỉ nhập số, tối thiểu `2s`, `max ≥ min + 2` |

---

## Hướng dẫn cài đặt & sử dụng

### Cách 1: Chạy trực tiếp file `.exe` (Khuyên dùng — không cần cài Python)

[![Tải TCCN-FCO-Auto.exe](https://img.shields.io/badge/TẢI%20NGAY-TCCN--FCO--Auto.exe-2ea44f?style=for-the-badge)](https://github.com/huyvu2512/tccn-fco/releases/latest/download/TCCN-FCO-Auto.exe)

1. Tải file `TCCN-FCO-Auto.exe` ở nút trên.
2. Mở **FC Online** ở chế độ **Cửa sổ (Windowed)** hoặc **Không viền (Borderless)** và vào màn hình **TTCN → DS của bạn**.
3. Bấm đúp chạy `TCCN-FCO-Auto.exe` và chọn **Yes** ở hộp thoại quyền Administrator (bắt buộc để Windows cho phép gửi thao tác vào cửa sổ game).
4. Bấm **Đặt** từng nút `(1)–(3)` và **Kéo** 3 khung `(K1–K3)` đúng vị trí trên game.
5. Chọn chế độ **Mua** hoặc **Bán**, chỉnh thời gian nghỉ (mặc định `3 → 7s`) và nhấn **BẮT ĐẦU (`F8`)**.

> [!NOTE]
> Khi chạy ở chế độ đọc ngầm, bạn có thể mở trình duyệt/ứng dụng khác đè lên cửa sổ game bình thường, chỉ lưu ý **không thu nhỏ (`_`)** cửa sổ FC Online xuống thanh taskbar.

### Cách 2: Chạy từ mã nguồn (Python)

```bash
git clone https://github.com/huyvu2512/tccn-fco.git
cd tccn-fco
pip install -r requirements.txt
```

Sau đó bấm đúp `run.bat` hoặc chạy:

```bash
python main.py
```

---

## Lưu trữ cấu hình

Mọi tọa độ nút, khung quét và thiết lập tốc độ được tự động lưu dùng chung cho tất cả các phiên bản tại:

```text
%APPDATA%\TCCN-FCO\config.json
```

Khi tải hoặc cập nhật lên phiên bản `.exe` mới, cấu hình cũ vẫn được giữ nguyên mà không cần thiết lập lại.

---

## Tuyên bố miễn trừ trách nhiệm

Dự án được phát triển phục vụ mục đích học tập, nghiên cứu về xử lý ảnh (OCR), Windows API (`SendInput` / `PostMessage`) và Windows Graphics Capture. Dự án không liên kết và không đại diện cho EA Sports hoặc Garena. Người dùng tự chịu trách nhiệm khi sử dụng công cụ.

---

## Giấy phép

Mã nguồn được phát hành theo giấy phép [GNU General Public License v3.0 (GPL-3.0)](./LICENSE).
