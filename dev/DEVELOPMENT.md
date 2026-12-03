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

### Đo hồi quy (bắt buộc khi sửa `tools\src\`)
Mọi thay đổi trong `tools\src\` phải được kiểm soát bằng benchmark theo **quy trình trong [BENCHMARKS.md](BENCHMARKS.md)**. Công cụ là `dev\bench.py`: `run` đo một phiên bản mã trên dữ liệu vào đóng băng; `compare` so hai lần chạy theo từng trang và xuất ảnh ghép trước/sau cho mọi vùng điểm ảnh thay đổi. Dữ liệu và kết quả nằm ở `no-upload-dev\bench\` (không phải `work\` hay `output\`).

## Quy ước
- **Xuống dòng & mã hóa:** LF và UTF-8 (`.gitattributes`, `.editorconfig`); riêng `.cmd`/`.bat` dùng CRLF.
- **Không commit:** `work\`, `output\`, `tools\pdf_translator\`, `tools\bin\`, `no-upload-dev\`, tệp PDF mẫu.
- **Phát hành:** cập nhật `CHANGELOG.md` từ `[Unreleased]` sang `[X.Y.Z]`, commit rồi đẩy tag `vX.Y.Z` để `.github/workflows/release.yml` tự tải Tesseract, build `pdf_translator.exe`, chạy toàn bộ test, kiểm tra gói ZIP < 180 MB và tạo GitHub Release kèm `SHA256SUMS.txt`.
