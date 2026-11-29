# Bộ chuyển đổi môi trường: Claude Code

> **Chỉ áp dụng cho Claude Code** (tab Code trong ứng dụng desktop Claude hoặc Claude Code dòng lệnh) chạy trên Windows. Tệp này được nạp tự động qua `CLAUDE.md`; agent khác bỏ qua.
>
> Tệp gom các chi tiết phụ thuộc vào cách Claude Code vận hành. Khi Claude Code thay đổi, chỉ cần sửa tệp này, không phải sửa `SKILL.md`.

## 1. Chạy lệnh công cụ

- Chạy **nguyên văn** các lệnh `tools\*.ps1` trong `SKILL.md` (chỉ thay giá trị trong `<...>`) bằng công cụ **PowerShell** của Claude Code.
- Nếu phiên Claude Code chỉ có công cụ **Bash**, vẫn chạy nguyên văn lệnh đó trong Bash: lệnh tự mở chương trình PowerShell có sẵn trên Windows. Riêng tệp có dấu `'` trong tên (vd `O'Brien 2024.pdf`), Bash làm hỏng đường dẫn; khi đó hãy đề nghị người dùng đổi tên tệp.
- `.claude/settings.json` của dự án cho phép sẵn đúng dạng lệnh này (qua cả công cụ PowerShell lẫn Bash) với 2 script `tools\prepare_pdf.ps1` và `tools\render_pdf.ps1`. Viết khác đi sẽ khiến Claude Code phải hỏi lại người dùng.
- **Mỗi lệnh chạy riêng một lần gọi**, không nối nhiều lệnh bằng `;`, `&&` hay `|`.

## 2. Lấy tệp PDF & xem trang

- **Tải lên tệp hoặc nêu đường dẫn:** dùng đúng đường dẫn `.pdf` người dùng đưa cho `-PdfPath` ở Bước 1. Nếu chỉ mô tả vị trí (vd "file PDF trong input"), tìm tệp `.pdf` trong thư mục đó một lần; có nhiều tệp thì hỏi người dùng chọn.
- **Không cần `Read` trực tiếp tệp `.pdf` với tham số `pages` (tránh lỗi `pdftoppm`):** Bước 1 (`prepare_pdf.ps1`) tự dựng sẵn toàn bộ ảnh xem trước `work\previews\page_XXXX.jpg` bằng PyMuPDF nhúng — mở xem trực tiếp các tệp `.jpg` này bằng công cụ `Read` là đủ, không cần bất kỳ công cụ ngoài nào.

## 3. Ánh xạ thao tác trong `SKILL.md` sang công cụ Claude Code

| Cách viết trong `SKILL.md` | Công cụ Claude Code |
| :--- | :--- |
| "đọc tệp", "đọc trọn 1 lần" (`si_visual_translation.md`) | `Read` cả tệp |
| "đọc theo từng đoạn" (`work\document_overview.txt` dài, `page_XXXX_ai.txt` hoặc `page_XXXX_spans.json`) | `Read` với `offset`/`limit` |
| "mở xem song song trong 1 lượt" ảnh preview trang & tệp `page_XXXX_ai.txt` | Nhiều lệnh `Read` trong **cùng một lượt trả lời**, mỗi lệnh một đường dẫn cụ thể, không dùng `*` |
| "ghi tệp tạm" (`work\glossary.md`, `work\translations\page_XXXX.json`) | `Write` tạo tệp hoàn chỉnh; khi chỉnh vài mục sau QA dùng `Edit` hoặc ghi lại tệp trang đó |
