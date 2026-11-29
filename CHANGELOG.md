# Changelog

Tất cả những thay đổi đáng chú ý của dự án **Luka-Canvas** sẽ được ghi lại trong tệp này.

## [Unreleased]

## [0.1.0] - 2026-11-29
### Added
- Khởi tạo kiến trúc **Luka-Canvas** (công cụ dịch PDF giữ nguyên 100% bố cục, bảng biểu, số liệu và bản vẽ CAD cho AI Agent trên Windows x64, Python 3.12.7):
  - `prepare_engine.py`, `ocr_parser.py`, `layout_barriers.py`: chế độ lai tự động (đọc lớp chữ native cho PDF điện tử; tự kích hoạt Tesseract 5.4.0 `--psm 11` song song đa nhân cho trang scan hoặc PDF chữ chuyển đường cong vector), trích rào chắn đường viền bảng vector (gộp đoạn thẳng hàng), lọc nhiễu `|` dọc bảng, và fallback `ocr-region` phóng đại 2× kèm dò xoay 0°/90°/270°.
  - `render_engine.py`: tham chiếu khung gọn theo `span_ids`, tự khớp ô bảng vector khép kín, xóa nền thông minh 3 chế độ (`solid`, `gradient_v`, `stroke_mask`), chuẩn hóa tiếng Việt `NFC`, fallback từng ký tự từ `NotoSans`/`NotoSans-Condensed` sang `DejaVuSans` (`≤ ≥ Φ ①–⑩`), xoay 4 góc `0/90/180/270` và báo cáo Auto-QA (`OVERFLOW`, `TINY_FONT`, `BOX_COLLISION`, `INVALID_SPAN_ID`).
  - `pdf_builder.py`: ghép PDF tuần tự ít RAM bằng PyMuPDF, giữ nguyên trang vector chưa dịch, nén thông minh theo trang, mặc định nhúng lớp chữ tiếng Việt ẩn tìm kiếm được (`--searchable`), tự đánh số `_2`/`_3` và dọn `work\` an toàn.
  - Kế thừa hệ thống bảo vệ đường dẫn (`path_guards.py`, `output_paths.py`, `transcript.py`, `_path_guards.ps1`), 2 wrapper PowerShell mỏng (`prepare_pdf.ps1`, `render_pdf.ps1`), bộ skill `pdf-visual-vi` cùng adapter chuẩn Antigravity 2.0 & Claude Code.
  - Script `fetch_tesseract.ps1` (khóa SHA-256 + tự cắt 25/51 DLL training thừa qua bảng PE import), `build_tool.ps1` (PyInstaller `--onedir`), CI/Release GitHub Actions và bộ kiểm thử tự động.
