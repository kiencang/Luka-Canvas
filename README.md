# Luka-Canvas

Công cụ AI Agent tự động dịch tài liệu PDF tiếng Anh sang tiếng Việt **giữ nguyên tuyệt đối hình ảnh, bảng biểu, số liệu và bản vẽ CAD**, xuất ra tệp PDF sắc nét (250 DPI) kèm lớp chữ tiếng Việt ẩn hỗ trợ tìm kiếm (`Ctrl+F`) và sao chép văn bản.

Không yêu cầu người dùng cài thêm Python, Poppler, Tesseract hay cấu hình API Key rời. Chỉ cần tải gói phát hành sẵn (`luka-canvas-win-x64.zip`) và mở thư mục dự án trong [Antigravity](https://antigravity.google/) hoặc [Claude Code](https://claude.com/product/claude-code) là dùng được ngay.

## Phù hợp nhất cho loại tài liệu nào?
- **Luka-Canvas:** catalog kỹ thuật, datasheet, bản vẽ CAD có đường kích thước/nhãn chỉ dẫn, biểu mẫu, sơ đồ dày đặc, slide, PDF scan hoặc PDF có chữ bị chuyển thành nét vector (thường 1–30 trang).
- **Gợi ý song hành:** Với sách, bài báo khoa học dài, báo cáo nhiều chữ có công thức LaTeX cần đọc mượt trên trình duyệt, bạn có thể dùng [Luka-Loop](https://github.com/kiencang/Luka-Loop).

## Cách sử dụng nhanh (Windows x64)
1. Tải tệp `luka-canvas-win-x64.zip` mới nhất ở mục **Releases** và giải nén.
2. **Với Antigravity:** mở Antigravity, chọn `Create Project` → `Add Folder` và chọn thư mục `luka-canvas` vừa giải nén.
   - Gửi tệp PDF trực tiếp vào khung chat (giới hạn ~10 MB) hoặc chép PDF lớn hơn vào thư mục `input\`, rồi nhắn: *"Dịch file PDF này sang tiếng Việt"*.
   - Có thể chọn preset **Turbo** với PDF từ nguồn tin cậy để tránh phải xác nhận lặp lại các lệnh chạy tool; với PDF lạ nên giữ **Request Review**.
3. **Với Claude Code:** mở thư mục `luka-canvas` và chấp nhận workspace trust để [`.claude/settings.json`](./.claude/settings.json) tự cấp quyền chạy sẵn cho 2 script trong `tools\`.
4. Tệp PDF kết quả sẽ tự động lưu tại `output\<tên_file_gốc>_visual_vi.pdf` (tự động đánh số `_2`, `_3` nếu trùng tên) và thư mục nháp `work\` sẽ tự được dọn sạch.

## Tuyên bố từ chối trách nhiệm
Công cụ này có thể được sử dụng cho mục đích nghiên cứu và học tập cá nhân.

`Luka-Canvas` cũng như người phát triển nó không đưa ra bất kỳ bảo đảm rõ ràng hay ngụ ý nào, cũng như không tuyên bố rằng công cụ sẽ vận hành hoàn hảo, chính xác hoặc cập nhật. Người phát triển sẽ không chịu trách nhiệm cho bất kỳ tổn thất hay thiệt hại nào phát sinh trực tiếp hoặc gián tiếp liên quan đến hoặc phát sinh từ việc sử dụng công cụ này.

## Cấu trúc dự án
- [`AGENTS.md`](./AGENTS.md) & [`.agents/skills/pdf-visual-vi/`](./.agents/skills/pdf-visual-vi/) — Quy trình 4 bước trung lập theo chuẩn đa-Agent.
- [`.agents/adapters/antigravity.md`](./.agents/adapters/antigravity.md) & [`.agents/adapters/claude-code.md`](./.agents/adapters/claude-code.md) — Bộ chuyển đổi riêng cho Antigravity 2.0 và Claude Code.
- [`CLAUDE.md`](./CLAUDE.md) & [`.claude/`](./.claude/) — Lối vào và cấu hình quyền cho Claude Code.
- [`tools/`](./tools/) — 2 wrapper PowerShell mỏng (`prepare_pdf.ps1`, `render_pdf.ps1`), mã nguồn Python (`tools/src/`), bộ font nhúng (`tools/assets/fonts/`) và script build/tải Tesseract portable.
- [`dev/DEVELOPMENT.md`](./dev/DEVELOPMENT.md) & [`dev/ARCHITECTURE.md`](./dev/ARCHITECTURE.md) — Hướng dẫn phát triển, build, kiểm thử và thiết kế kiến trúc.

## Giấy phép & Thành phần Bên thứ ba (License & Third-Party Notices)

- **Mã nguồn gốc của `Luka-Canvas`** được cấp phép theo **MIT License**. Xem [`LICENSE`](./LICENSE). Phạm vi gồm:
  - Agent, Skill, bộ chuyển đổi;
  - script PowerShell trong [`tools/`](./tools/);
  - mã nguồn tự viết trong [`tools/src/`](./tools/src/);
  - bộ kiểm thử [`tests/`](./tests/).
- **Gói phát hành `luka-canvas-win-x64.zip`** (build tự động qua GitHub Actions) đóng kèm các thành phần bên thứ ba, mỗi thành phần theo giấy phép riêng:
  - **PyMuPDF / MuPDF** (trong `tools/pdf_translator/`): **AGPL-3.0**. Do đó bản nhị phân kết hợp `pdf_translator.exe` tuân theo AGPL-3.0. Toàn bộ mã nguồn tương ứng được công khai tại [`tools/src/`](./tools/src/).
  - **Python 3.12.7** (PSF-2.0), **Pillow** (MIT-CMU), **NumPy** (BSD-3-Clause), **OpenSSL** (Apache-2.0), **PyInstaller** (GPL-2.0-or-later kèm *Bootloader Exception*), Microsoft Visual C++ Runtime.
  - **Tesseract OCR 5.4.0** và dữ liệu `eng.traineddata` (Apache-2.0) cùng các thư viện đi kèm bản dựng UB-Mannheim (trong `tools/bin/tesseract/`). Trong đó có **JBIG-KIT** (GPL-2.0-or-later), **GNU libiconv** (LGPL-2.1-or-later) và **GCC runtime** (GPL-3.0 kèm *GCC Runtime Library Exception*).
  - **Noto Sans** (SIL OFL 1.1) và **DejaVu Sans** (Bitstream Vera License) trong `tools/assets/fonts/`.

Xem đầy đủ thông báo bản quyền tại [`THIRD_PARTY_LICENSES.md`](./THIRD_PARTY_LICENSES.md) và toàn văn giấy phép tại thư mục [`licenses/`](./licenses/).
