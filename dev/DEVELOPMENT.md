# Hướng dẫn phát triển Luka-Canvas

Tệp này dành cho người và AI agent khi **phát triển, sửa lỗi hoặc kiểm thử chính công cụ**. Khi dịch tài liệu, làm theo `AGENTS.md` và `SKILL.md`.

## Môi trường phát triển
- Windows 10/11 x64, Windows PowerShell 5.1 và PowerShell 7 (`pwsh`).
- Python **3.12.7** (khớp CI): `python -m pip install -r tools\src\requirements-build.txt` (`PyMuPDF`, `Pillow`, `NumPy`, `PyInstaller`).
- Tải bộ Tesseract 5.4.0 portable + `tessdata_best/eng.traineddata` (đã khóa SHA-256 và lọc bỏ DLL training thừa):

```powershell
.\tools\fetch_tesseract.ps1
```

## Build và Kiểm thử

```powershell
.\tools\build_tool.ps1                     # build tools\pdf_translator\pdf_translator.exe
$env:PYTHONUTF8='1'
ruff check tools/src tests                 # kiểm tra tĩnh
python -m unittest discover -s tests -p "test_*.py" -v
```

- **Build lại exe sau mọi thay đổi trong `tools\src\`** trước khi chạy test PowerShell hoặc kiểm thử dịch thật.
- Sau mọi thay đổi ở `AGENTS.md`, `CLAUDE.md`, `.agents/**`, `.claude/**` hoặc `tools\*.ps1`, chạy `tests\test_skill_contracts.py` để xác minh đồng bộ tham số, giá trị mặc định, dòng stdout và kích thước SI.

### Đo hồi quy bố cục (khi sửa `render_engine.py`)
> **Dữ liệu benchmark lâu dài, kết quả theo từng phiên bản và catalog JIS 14 trang:** xem [BENCHMARKS.md](BENCHMARKS.md) (lưu ở `no-upload-dev\bench\`, không lưu trong `work\`/`output\`). Các lệnh dưới đây dùng thư mục tạm `work	*`; để so với mốc chính thức hãy dùng đường dẫn trong BENCHMARKS.md.

Với bộ tài liệu thử trong `work\t*` (mỗi thư mục đã `prepare` và có `translations\`), lưu số liệu mốc trước khi sửa rồi so lại sau khi **build lại exe**:

```powershell
python dev\layout_metrics.py --glob "t*" --exclude t06 --out work\metrics_before.json --render --snap work\snap_before
# ... sửa mã, build lại exe ...
python dev\layout_metrics.py --glob "t*" --exclude t06 --out work\metrics_after.json --render --snap work\snap_after
```

Chỉ số gồm số mục co nhỏ, độ chênh cỡ chữ trong nhóm, nhóm trộn font và số cảnh báo theo loại; luôn xem thêm ảnh trong `snap_*` vì số liệu không thay thế được việc nhìn trang.

## Quy ước
- **Xuống dòng & mã hóa:** LF và UTF-8 (`.gitattributes`, `.editorconfig`); riêng `.cmd`/`.bat` dùng CRLF.
- **Không commit:** `work\`, `output\`, `tools\pdf_translator\`, `tools\bin\`, `no-upload-dev\`, tệp PDF mẫu.
- **Phát hành:** cập nhật `CHANGELOG.md` từ `[Unreleased]` sang `[X.Y.Z]`, commit rồi đẩy tag `vX.Y.Z` để `.github/workflows/release.yml` tự tải Tesseract, build `pdf_translator.exe`, chạy toàn bộ test, kiểm tra gói ZIP < 180 MB và tạo GitHub Release kèm `SHA256SUMS.txt`.
