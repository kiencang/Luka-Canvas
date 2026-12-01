# Third-Party Licenses & Notices

Mã nguồn gốc của dự án **Luka-Canvas** được phát hành theo [MIT License](./LICENSE). Phạm vi gồm:
- `AGENTS.md`, `CLAUDE.md`, thư mục `.agents/` (skill, bộ chuyển đổi), `.claude/`;
- các script PowerShell trong `tools/`;
- bộ mã nguồn tự viết trong `tools/src/`;
- bộ kiểm thử `tests/` và tài liệu `dev/`.

Tuy nhiên, gói phát hành `luka-canvas-win-x64.zip` (tự build trên GitHub Actions) còn phân phối kèm các thành phần của bên thứ ba dưới giấy phép riêng của chúng. Các thành phần này nằm ở ba nơi:
- `tools/pdf_translator/`: công cụ thực thi dựng sẵn;
- `tools/bin/tesseract/`: bộ Tesseract OCR portable;
- `tools/assets/fonts/`: phông chữ.

Toàn văn các giấy phép nằm trong thư mục [`licenses/`](./licenses/).

---

## 1. Công cụ thực thi `tools/pdf_translator/` (PyInstaller, build từ [`tools/build_tool.ps1`](./tools/build_tool.ps1))

| Thành phần | Tệp tiêu biểu | Chủ sở hữu / Nguồn | Giấy phép | Toàn văn |
| :--- | :--- | :--- | :--- | :--- |
| **PyMuPDF / MuPDF** | `_internal/pymupdf/` | Artifex Software, Inc. | **AGPL-3.0** | [licenses/AGPL-3.0.txt](./licenses/AGPL-3.0.txt) |
| **Python 3.12.7** (kèm libffi, bzip2, xz, mpdecimal… trong bản Windows) | `python312.dll`, `python3.dll`, `libffi-8.dll`, `base_library.zip`, `*.pyd` | Python Software Foundation & các tác giả liên quan | **PSF-2.0** và các giấy phép đi kèm | [licenses/Python-3.12-LICENSE.txt](./licenses/Python-3.12-LICENSE.txt) |
| **OpenSSL 3.0.15** | `libcrypto-3.dll` | The OpenSSL Authors | **Apache-2.0** | [licenses/Apache-2.0.txt](./licenses/Apache-2.0.txt) |
| **Pillow** (kèm các thư viện ảnh nhúng) | `_internal/PIL/` | Jeffrey A. Clark và cộng sự; Secret Labs AB; Fredrik Lundh | **MIT-CMU** và các giấy phép đi kèm | [licenses/Pillow-MIT-CMU.txt](./licenses/Pillow-MIT-CMU.txt) |
| **NumPy** (kèm OpenBLAS, LAPACK, GCC runtime) | `_internal/numpy/`, `numpy.libs/` | NumPy Developers & các tác giả liên quan | **BSD-3-Clause** và các giấy phép đi kèm | [licenses/NumPy-BSD-3-Clause.txt](./licenses/NumPy-BSD-3-Clause.txt) |
| **PyInstaller** | Bootloader của `pdf_translator.exe` & runtime hooks | PyInstaller Development Team | **GPL-2.0-or-later** (kèm Bootloader Exception) & **Apache-2.0** | [licenses/PyInstaller-COPYING.txt](./licenses/PyInstaller-COPYING.txt) |
| **psutil**, **PyYAML**, **charset-normalizer** (chỉ có khi môi trường build cài sẵn) | `_internal/psutil/`, `_internal/yaml/`, `_internal/charset_normalizer/` | Các tác giả tương ứng | **BSD-3-Clause** / **MIT** / **MIT** | [psutil](./licenses/psutil-BSD-3-Clause.txt), [PyYAML](./licenses/PyYAML-MIT.txt), [charset-normalizer](./licenses/charset-normalizer-MIT.txt) |
| **Microsoft Visual C++ Runtime & UCRT** | `MSVCP140.dll`, `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `ucrtbase.dll`, `api-ms-win-*.dll` | Microsoft Corporation | Microsoft Runtime Redistribution Terms | Xem mục 4 |

### PyMuPDF / MuPDF và AGPL-3.0
- `pdf_translator.exe` liên kết trực tiếp với PyMuPDF / MuPDF, nên **bản phân phối nhị phân kết hợp tuân theo AGPL-3.0**. Mã nguồn tự viết vẫn giữ MIT; MIT tương thích với AGPL-3.0.
- Toàn bộ mã nguồn phía ứng dụng dùng để build `pdf_translator.exe` được công khai tại [`tools/src/`](./tools/src/):
  - [`cli.py`](./tools/src/cli.py), [`prepare_engine.py`](./tools/src/prepare_engine.py), [`ocr_parser.py`](./tools/src/ocr_parser.py), [`ocr_style.py`](./tools/src/ocr_style.py), [`layout_barriers.py`](./tools/src/layout_barriers.py);
  - [`render_engine.py`](./tools/src/render_engine.py), [`pdf_builder.py`](./tools/src/pdf_builder.py), [`output_paths.py`](./tools/src/output_paths.py), [`path_guards.py`](./tools/src/path_guards.py), [`transcript.py`](./tools/src/transcript.py);
  - danh sách phiên bản phụ thuộc: [`requirements-build.txt`](./tools/src/requirements-build.txt).
- Mã nguồn thượng nguồn của PyMuPDF và MuPDF do Artifex Software công khai tại <https://github.com/pymupdf/PyMuPDF> và <https://mupdf.com/>.

---

## 2. Bộ Tesseract OCR portable `tools/bin/tesseract/` (tải bằng [`tools/fetch_tesseract.ps1`](./tools/fetch_tesseract.ps1))

- **Nguồn:** bản dựng Windows của UB-Mannheim, `tesseract-ocr-w64-setup-5.4.0.20240606.exe` (<https://github.com/UB-Mannheim/tesseract>).
- **Cách dùng:** `pdf_translator.exe` chỉ gọi `tesseract.exe` như một chương trình độc lập qua tiến trình con, không liên kết vào mã của Luka-Canvas.
- Các DLL đi kèm là thư viện phụ thuộc của chính Tesseract trong bản dựng đó.

| Thành phần | Tệp | Giấy phép | Toàn văn |
| :--- | :--- | :--- | :--- |
| **Tesseract OCR 5.4.0** | `tesseract.exe`, `libtesseract-5.dll`, `LICENSE.txt` | **Apache-2.0** | [licenses/Apache-2.0.txt](./licenses/Apache-2.0.txt) |
| **tessdata_best `eng.traineddata`** (4.1.0) | `tessdata/eng.traineddata` | **Apache-2.0** | [licenses/Apache-2.0.txt](./licenses/Apache-2.0.txt) |
| **Leptonica** | `libleptonica-6.dll` | **BSD-2-Clause** (Leptonica license) | <http://leptonica.org/about-the-license.html> |
| **JBIG-KIT** | `libjbig-0.dll` | **GPL-2.0-or-later** | [licenses/GPL-2.0.txt](./licenses/GPL-2.0.txt) |
| **GNU libiconv** | `libiconv-2.dll` | **LGPL-2.1-or-later** | [licenses/LGPL-2.1.txt](./licenses/LGPL-2.1.txt) |
| **GCC runtime** (libgcc, libstdc++) | `libgcc_s_seh-1.dll`, `libstdc++-6.dll` | **GPL-3.0-or-later WITH GCC-exception-3.1** | [licenses/GPL-3.0-with-GCC-exception-3.1.txt](./licenses/GPL-3.0-with-GCC-exception-3.1.txt) |
| **mingw-w64 winpthreads** | `libwinpthread-1.dll` | **MIT** & **ZPL-2.1** | <https://github.com/mingw-w64/mingw-w64> |
| **OpenSSL 3** | `libcrypto-3-x64.dll` | **Apache-2.0** | [licenses/Apache-2.0.txt](./licenses/Apache-2.0.txt) |
| **LERC** | `libLerc.dll` | **Apache-2.0** | [licenses/Apache-2.0.txt](./licenses/Apache-2.0.txt) |
| **libarchive** | `libarchive-13.dll` | **BSD-2-Clause** | <https://github.com/libarchive/libarchive/blob/master/COPYING> |
| **BLAKE2 (libb2)** | `libb2-1.dll` | **CC0-1.0** | <https://github.com/BLAKE2/libb2/blob/master/COPYING> |
| **bzip2** | `libbz2-1.dll` | **bzip2-1.0.6** | <https://sourceware.org/bzip2/> |
| **libdeflate** | `libdeflate.dll` | **MIT** | <https://github.com/ebiggers/libdeflate/blob/master/COPYING> |
| **Expat** | `libexpat-1.dll` | **MIT** | <https://github.com/libexpat/libexpat/blob/master/COPYING> |
| **GIFLIB** | `libgif-7.dll` | **MIT** | <https://sourceforge.net/projects/giflib/> |
| **libjpeg-turbo** | `libjpeg-8.dll` | **IJG**, **BSD-3-Clause** & **Zlib** | <https://github.com/libjpeg-turbo/libjpeg-turbo/blob/main/LICENSE.md> |
| **LZ4** | `liblz4.dll` | **BSD-2-Clause** | <https://github.com/lz4/lz4/blob/dev/lib/LICENSE> |
| **XZ Utils (liblzma)** | `liblzma-5.dll` | **0BSD** / Public Domain | <https://tukaani.org/xz/> |
| **OpenJPEG** | `libopenjp2-7.dll` | **BSD-2-Clause** | <https://github.com/uclouvain/openjpeg/blob/master/LICENSE> |
| **libpng** | `libpng16-16.dll` | **libpng-2.0** | <http://www.libpng.org/pub/png/src/libpng-LICENSE.txt> |
| **LibTIFF** | `libtiff-6.dll` | **libtiff** | <https://gitlab.com/libtiff/libtiff/-/blob/master/LICENSE.md> |
| **libwebp** (kèm sharpyuv) | `libwebp-7.dll`, `libwebpmux-3.dll`, `libsharpyuv-0.dll` | **BSD-3-Clause** | <https://chromium.googlesource.com/webm/libwebp/+/refs/heads/main/COPYING> |
| **Zstandard** | `libzstd.dll` | **BSD-3-Clause** | <https://github.com/facebook/zstd/blob/dev/LICENSE> |
| **zlib** | `zlib1.dll` | **Zlib** | <https://zlib.net/zlib_license.html> |

### Thành phần copyleft trong bộ Tesseract
- **Mã nguồn tương ứng:**
  - JBIG-KIT (GPL-2.0-or-later): <https://www.cl.cam.ac.uk/~mgk25/jbigkit/>
  - GNU libiconv (LGPL-2.1-or-later): <https://www.gnu.org/software/libiconv/>
  - GCC runtime: <https://gcc.gnu.org/>
  - Công thức build của UB-Mannheim: <https://github.com/UB-Mannheim/tesseract>
- Các DLL này được phân phối nguyên bản, không chỉnh sửa. `libiconv-2.dll` là thư viện liên kết động nên người dùng có thể thay bằng bản tương thích khác.

---

## 3. Phông chữ `tools/assets/fonts/`

| Thành phần | Tệp | Giấy phép | Toàn văn |
| :--- | :--- | :--- | :--- |
| **Noto Sans** (Regular, Bold, Italic, BoldItalic, Condensed, CondensedBold) | `NotoSans-*.ttf` | **SIL Open Font License 1.1** — Copyright 2022 The Noto Project Authors | [licenses/OFL-1.1-Noto.txt](./licenses/OFL-1.1-Noto.txt) |
| **DejaVu Sans** (Regular, Bold) | `DejaVuSans*.ttf` | **Bitstream Vera Fonts License**; phần sửa đổi của DejaVu thuộc phạm vi công cộng (Public Domain); glyph Arev theo giấy phép Arev | [licenses/DejaVu-Fonts.txt](./licenses/DejaVu-Fonts.txt) |

Phông chữ được dùng nguyên bản, không sửa đổi. Luka-Canvas vẽ chữ bằng các phông này vào ảnh trang PDF đầu ra.

---

## 4. Microsoft Visual C++ Runtime & Universal CRT
Các tệp `MSVCP140.dll`, `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `ucrtbase.dll` và bộ `api-ms-win-crt-*.dll` / `api-ms-win-core-*.dll` mang bản quyền `© Microsoft Corporation. All rights reserved.`. Chúng chỉ được đóng gói lại như thành phần runtime phụ trợ đi kèm bản dựng Python portable trên Windows (xem thêm mục *Additional Conditions for this Windows binary build* trong [licenses/Python-3.12-LICENSE.txt](./licenses/Python-3.12-LICENSE.txt)).
