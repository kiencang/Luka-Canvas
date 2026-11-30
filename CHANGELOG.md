# Changelog

Tất cả những thay đổi đáng chú ý của dự án **Luka-Canvas** sẽ được ghi lại trong tệp này.

## [Unreleased]

## [0.2.1] - 2026-11-30
### Improved (5 nguyên lý tổng quát về nền, quang học NotoSans & đồng bộ kiểu chữ)
- `render_engine.py`:
  - **Tái tạo nền tổng quát (`gradient_h` + chống gradient giả trên viền bảng):** hỗ trợ đầy đủ chuyển sắc ngang (kèm nội suy theo cột từ dải sạch trên/dưới cho banner nhiều điểm dừng), giới hạn vòng lấy mẫu nằm trong vách ô bảng `clip_bounds`, đồng thuận đa cạnh loại cạnh ngoại lai và kiểm tra tương quan chéo để không bao giờ tô xám loang trong ô bảng trắng.
  - **Định vị quang học chuẩn `NotoSans` (`cap_metrics` / `line_ink_vbounds`):** bù chính xác khoảng rỗng đầu dòng `cap_top = 35%` của `NotoSans` cho cả căn giữa hộp (`valign="middle"`, hết hẳn hiện tượng chữ tụt đáy hộp) lẫn căn đỉnh (`valign="top"`, tự động kích hoạt cho văn xuôi nhiều dòng căn trái và neo về đúng dòng đầu `base_box[1]` để thẳng hàng số thứ tự gốc, kế thừa bước dòng gốc từ `span_ids`).
  - **Hiệu chuẩn `_layout_fit` theo chiều cao mực FreeType thực & chuyển `NotoSans-Condensed` sớm:** loại bỏ trần ép nhỏ dòng đơn, giữ trọn chiều cao chữ hoa tương đương bản gốc.
  - **Pass 2 Đồng bộ kiểu chữ toàn trang (`_harmonize_sibling_groups`):** tự động khóa chung 1 cỡ chữ và 1 họ font (`normal`/`condensed`) cho các mục cùng cấp thiết kế (danh sách gạch đầu dòng, cột bảng lặp lại, hộp nhãn pill).
  - **Khớp ô bảng chính xác hơn:** lề trong ô `+2/-2` (xóa sạch chữ sát vách như nét `P` mà giữ nguyên viền) và nới 1px viền khử răng cưa ngoài rào chắn.
- `prepare_engine.py`: ước lượng `size_px` cho trang OCR theo lớp ký tự TrueType (`cap+desc: /0,95`, `cap-only: /0,74`, `x-height: /0,56`) để các dòng có và không có nét đuôi (`g, j, p, q, y`) cho cùng cỡ chữ đồng nhất.
- `layout_barriers.py`: đổi `_pixel_barrier_limit` sang khoảng cách màu **RGB** (dừng chuẩn tại viền hộp xám nhạt trên nền màu); mở rộng `detect_table_cells_around` hỗ trợ ô bảng hở mép ngoài (không kẻ viền dọc 2 biên) và chặn vách dọc nhảy sang bảng kế bên qua khe hở.
- `tests/test_render_engine.py`: bổ sung 6 bài kiểm thử hồi quy khóa chặt cả 5 nguyên lý (`38/38` Python `unittest` PASS).

## [0.2.0] - 2026-11-30
### Added & Improved
- **Toàn cảnh tài liệu & Nhất quán thuật ngữ (`work\document_overview.txt` + `work\glossary.md`):**
  - `prepare_engine.py` & `cli.py`: xuất thêm tệp văn bản tiếng Anh sạch, không tọa độ `work\document_overview.txt` (có tự nhận diện thứ tự đọc 2 cột và lọc nhiễu số/OCR) và in dòng `Wrote overview -> ...`.
  - `SKILL.md`: bổ sung **Bước 1b** yêu cầu Agent đọc `work\document_overview.txt` và chốt bảng thuật ngữ & văn phong `work\glossary.md` trước khi dịch cụm trang đầu tiên.
- **Góc nhìn gọn cho AI (`work\pages\page_XXXX_ai.txt`, giảm ~20× dung lượng / token đầu vào):**
  - `prepare_engine.py`: xuất tệp rút gọn 1 dòng/span `page_XXXX_ai.txt` bỏ vỏ JSON và các ô số liệu/mã có chữ số, **giữ nguyên 100% mã ID gốc `S...`** (không đánh số lại) và giữ nguyên vẹn `page_XXXX_spans.json` cho `render_engine.py` tra tọa độ chuẩn tới 0 pixel; luôn giữ lại các từ thuần chữ cái IN HOA (như `TOTAL`, `PRICE`, `SCOPE`) để không ẩn nhầm tiêu đề.
- **Nâng cấp sâu chất lượng dịch thuật (`si_visual_translation.md`):**
  - Kế thừa bộ chuẩn ngữ nghĩa & văn phong từ `luka-loop` (ưu tiên chính xác ý nghĩa & tiếng Việt tự nhiên, tư duy 2 pha dịch trọn câu/đoạn trước khi gom `span_ids`, tái cấu trúc cú pháp có kiểm soát, giữ thang mức khẳng định/nhân quả/rào đón/biên logic, xử lý câu vắt trang, khử gạch nối cuối dòng và ví dụ đối chiếu *few-shot*).
- `AGENTS.md`, `.agents/adapters/{antigravity,claude-code}.md`, `tests/test_cli.py`: cập nhật quy tắc an toàn prompt-injection cho các tệp mới, ánh xạ công cụ và bổ sung bài kiểm thử hồi quy (`32/32` Python `unittest` PASS).

## [0.1.1] - 2026-11-29
### Fixed & Improved
- `ocr_parser.py`: dùng `csv.QUOTE_NONE` khi đọc Tesseract TSV để không bị nuốt hàng trăm span khi văn bản có dấu ngoặc kép `"` (ví dụ cỡ ren `1/8"`, `1/4"`); mở rộng bộ nhận diện mã linh kiện/ren (`Rc1/8`, `F-ACQ12LB`, `CMSG`, `SPCC`) và ký tự đơn lẻ.
- `prepare_engine.py`, `ocr_parser.py`, `prepare_pdf.ps1`, `cli.py`, `SKILL.md`: đặt `OMP_THREAD_LIMIT=1` khi chạy Tesseract đa luồng tránh tranh chấp luồng OpenMP, nâng timeout OCR mặc định lên `45s` và thêm cơ chế tự thử lại tuần tự 1 lần khi timeout.
- `layout_barriers.py`: trích thêm đường chéo chia ô tiêu đề bảng (`diag_lines`), lọc nét chữ vector `[`/`]`/`I`/`l` (theo chiều dài `>= 24px` và tỷ lệ cạnh `>= 8:1`) không bị nhận nhầm làm đường viền dọc bảng, và thêm `trim_box_to_edge_barriers` cắt lẹm khung OCR chạm vào đường gạch chân tiêu đề.
- `render_engine.py`: hỗ trợ ô tiêu đề chia chéo, bảo vệ nét vẽ CAD có màu trong `stroke_mask`, giãn khung chữ xoay 90°/270° đúng theo trục dọc kèm căn giữa bounding-box chống cắt dấu tiếng Việt, và tránh cảnh báo `TINY_FONT` giả khi cỡ gốc vốn `< 16px`.
- `pdf_builder.py`: tính đúng cỡ chữ lớp tìm kiếm ẩn cho nhãn xoay 90°/270° theo bề rộng dải chữ (`rect.width`) và cỡ hiển thị thực tế (`size_px`).
- `tests/`: bổ sung 5 bài kiểm thử hồi quy cho TSV chứa dấu `"`, ô chia chéo, nhãn xoay 90°, cắt lẹm gạch chân tiêu đề và lọc nét chữ `[`/`]`.

## [0.1.0] - 2026-11-29
### Added
- Khởi tạo kiến trúc **Luka-Canvas** (công cụ dịch PDF giữ nguyên 100% bố cục, bảng biểu, số liệu và bản vẽ CAD cho AI Agent trên Windows x64, Python 3.12.7):
  - `prepare_engine.py`, `ocr_parser.py`, `layout_barriers.py`: chế độ lai tự động (đọc lớp chữ native cho PDF điện tử; tự kích hoạt Tesseract 5.4.0 `--psm 11` song song đa nhân cho trang scan hoặc PDF chữ chuyển đường cong vector), trích rào chắn đường viền bảng vector (gộp đoạn thẳng hàng), lọc nhiễu `|` dọc bảng, và fallback `ocr-region` phóng đại 2× kèm dò xoay 0°/90°/270°.
  - `render_engine.py`: tham chiếu khung gọn theo `span_ids`, tự khớp ô bảng vector khép kín, xóa nền thông minh 3 chế độ (`solid`, `gradient_v`, `stroke_mask`), chuẩn hóa tiếng Việt `NFC`, fallback từng ký tự từ `NotoSans`/`NotoSans-Condensed` sang `DejaVuSans` (`≤ ≥ Φ ①–⑩`), xoay 4 góc `0/90/180/270` và báo cáo Auto-QA (`OVERFLOW`, `TINY_FONT`, `BOX_COLLISION`, `INVALID_SPAN_ID`).
  - `pdf_builder.py`: ghép PDF tuần tự ít RAM bằng PyMuPDF, giữ nguyên trang vector chưa dịch, nén thông minh theo trang, mặc định nhúng lớp chữ tiếng Việt ẩn tìm kiếm được (`--searchable`), tự đánh số `_2`/`_3` và dọn `work\` an toàn.
  - Kế thừa hệ thống bảo vệ đường dẫn (`path_guards.py`, `output_paths.py`, `transcript.py`, `_path_guards.ps1`), 2 wrapper PowerShell mỏng (`prepare_pdf.ps1`, `render_pdf.ps1`), bộ skill `pdf-visual-vi` cùng adapter chuẩn Antigravity 2.0 & Claude Code.
  - Script `fetch_tesseract.ps1` (khóa SHA-256 + tự cắt 25/51 DLL training thừa qua bảng PE import), `build_tool.ps1` (PyInstaller `--onedir`), CI/Release GitHub Actions và bộ kiểm thử tự động.
