# Bản Thiết kế Kiến trúc Chi tiết: Ứng dụng Dịch PDF Giữ Nguyên Bố cục (Agent-Driven)

> [!NOTE]
> Bản thiết kế này chuyển hóa đặc tả kỹ thuật gốc (vốn thiết kế cho app Tkinter gọi API rời) sang mô hình **công cụ Portable CLI kết hợp AI Agent** (Antigravity 2.0, Claude Code và các agent tương thích): người dùng chỉ cần tải gói ZIP giải nén và sử dụng ngay — **không cần cài Python, Poppler, Tesseract hay cấu hình API Key riêng**, đồng thời **tái sử dụng ~60–70% nền tảng hạ tầng đã kiểm chứng từ Luka-Loop**.
>
> **Các quyết định kiến trúc đã chốt:**
> - **Python:** `3.12.7` (đồng bộ CI `windows-latest` và Luka-Loop).
> - **Ngôn ngữ OCR nhúng:** chỉ nhúng tiếng Anh (`tessdata_best/eng.traineddata`, ~15 MB).
> - **Định dạng PDF đầu ra:** mặc định bật lớp chữ tiếng Việt ẩn (`--searchable`) để giữ nguyên bố cục 250 DPI nhưng vẫn `Ctrl+F` và copy được văn bản.
> - **Nguồn binary Tesseract Windows trong CI:** bản build chính thức **UB-Mannheim** (giải nén bằng `7z` trong GitHub Actions, lọc chỉ giữ `tesseract.exe` + `.dll` cần thiết, khóa chặt phiên bản và SHA-256).

---

## 1. Định vị sản phẩm & Kiến trúc tổng thể

### 1.1. Định vị so với Luka-Loop
Hai dự án bổ trợ trực tiếp cho nhau theo loại tài liệu:
- **Luka-Loop:** tối ưu cho bài báo khoa học, sách, báo cáo dài (dàn lại HTML 1 cột hoặc HTML theo trang, công thức LaTeX, đọc mượt, file nhẹ).
- **Dự án mới (tên tạm: `Luka-Canvas` / `pdf-visual-vi`):** tối ưu cho **catalog kỹ thuật, datasheet, bản vẽ CAD, biểu mẫu, sơ đồ có đường kích thước/mũi tên, slide, PDF scan phức tạp** (thường 1–30 trang), nơi ưu tiên tuyệt đối việc **giữ nguyên từng milimét đồ họa gốc**.

### 1.2. Kiến trúc 2 lớp & Luồng xử lý 4 bước khép kín

Hệ thống tách rạch ròi giữa **động cơ xử lý cục bộ** (đóng gói thành 1 tệp `.exe` duy nhất gọi qua wrapper PowerShell mỏng) và **AI Agent** (đảm nhiệm trí tuệ ngữ nghĩa + thị giác soát lỗi):

```mermaid
flowchart LR
    PDF["PDF đầu vào (Đĩa hoặc Chat Antigravity)"] --> P1["Bước 1: Prepare (Local EXE)"]
    P1 -->|"Ảnh 250 DPI + Preview 1600px + Spans JSON"| P2["Bước 2: Lọc, Gom & Dịch (AI Agent)"]
    P2 -->|"Translation JSON (dùng span_ids)"| P3["Bước 3: Render & Auto-QA (Local EXE)"]
    P3 -->|"QA có cảnh báo OVERFLOW / TINY_FONT"| QA{"Agent soát ảnh preview"}
    QA -->|"Sửa JSON đúng trang lỗi"| P3
    QA -->|"Đạt chuẩn"| P4["Bước 4: Build PDF & Dọn work (Local EXE)"]
    P3 -->|"QA sạch 100%"| P4
    P4 --> OUT["output/ten_file_visual_vi.pdf (250 DPI + lớp chữ tìm kiếm)"]
```

**Nguyên tắc phân vai cốt lõi:**
- **Local EXE làm phần hình học & nặng CPU:** tách ảnh, trích chữ native/OCR, đo khoảng trống tới đường viền bảng, tính màu nền/chữ, xóa nền, dàn dòng + co cỡ chữ tiếng Việt chuẩn NFC, xoay góc, phát hiện tràn viền, ghép PDF tuần tự.
- **AI Agent làm phần ngữ nghĩa & thị giác:** nhìn ảnh preview kết hợp danh sách `spans` có mã `id` để phân biệt *văn bản cần dịch* với *mã sản phẩm/số liệu đo/ký hiệu CAD cần giữ nguyên*, gom nhóm đoạn/ô bảng, dịch sang tiếng Việt súc tích và kiểm tra trực quan các trang có cảnh báo.

---

## 2. Ngăn xếp công nghệ, Python 3.12.7 & Ngân sách dung lượng (< 200 MB)

> [!IMPORTANT]
> Thay toàn bộ `Poppler (pdftoppm/pdfinfo)` + `pypdf` bằng **`PyMuPDF`** (`pymupdf`) để loại bỏ bản quyền GPL của Poppler, giảm số binary con, đọc trực tiếp **lớp chữ gốc (Native Text Layer)** và phát hiện đường kẻ bảng vector.

| Thành phần | Phiên bản ghim | Vai trò trong hệ thống | Dung lượng nén dự kiến |
| --- | --- | --- | ---: |
| **Python + PyInstaller (`--onedir`)** | **Python 3.12.7**, `pyinstaller==6.20.0` | Runtime nhúng, khởi động nhanh không giải nén `%TEMP%` | ~12 MB |
| **PyMuPDF (`pymupdf`)** | `1.28.2` (đồng bộ Luka-Loop) | Render PNG 250 DPI & JPEG preview, đọc Native Text/Style/Drawings, xử lý `/Rotate`, ghép PDF tuần tự + lớp chữ ẩn | ~16 MB |
| **Pillow (`PIL`)** | `11.1.x` | Xử lý pixel, dựng chữ TrueType tiếng Việt, xoay góc `0/90/180/270` | ~3 MB |
| **NumPy** | `2.1.x` | Lấy mẫu màu nền vòng viền, tính phân vị, tạo mặt nạ xóa nét chữ (`stroke_mask`) | ~13 MB |
| **Tesseract OCR + DLL Windows** | `5.4.x` / `5.5.x` (Apache 2.0) | Chỉ chạy cho trang scan, vùng ảnh có chữ hoặc lệnh `ocr-region` | ~12–15 MB |
| **Dữ liệu OCR `eng.traineddata`** | `tessdata_best` (cố định commit + SHA-256) | Nhận diện chính xác chữ nhỏ trong bảng kỹ thuật/catalog | ~15 MB |
| **Bộ font nhúng (`assets/fonts/`)** | `NotoSans` (4 kiểu) + `DejaVuSans` (2 kiểu) | Tiếng Việt đầy đủ + fallback từng ký tự cho `≤ ≥ ± Φ Ø µ ①–⑩` | ~2,5 MB |
| **Tổng gói phân phối (`*-win-x64.zip`)** | — | **Đạt sâu dưới ngưỡng 200 MB (dư > 115 MB)** | **~73 – 80 MB** |

*(Ghi chú: Đã đối chiếu trực tiếp từ bản build thật của Luka-Loop trên Python 3.12.7 + PyMuPDF 1.28.2: `58,3 MB` chưa nén ≈ `26–28 MB` sau nén ZIP.)*

---

## 3. Thiết kế Chi tiết 4 Mô-đun Lõi

### 3.1. Mô-đun 1: Chuẩn bị & Trích xuất Văn bản Lai (`prepare_engine.py` + `ocr_parser.py`)

#### A. Phân loại trang tự động (Hybrid Extraction)
Thay vì chạy Tesseract OCR mù quáng cho mọi trang, mỗi trang đi qua quy trình quyết định 3 nhánh:

```mermaid
flowchart TD
    S["Trang PDF (đã đưa về unrotated_page)"] --> R["Render ảnh gốc 250 DPI (PNG) + Preview 1600px (JPEG)"]
    S --> N["Đọc Native Text qua get_text('dict', flags=~TEXT_PRESERVE_IMAGES)"]
    N --> C{"Có chữ native đủ mật độ & không bị ảnh lớn che chữ?"}
    C -->|"Trang điện tử thuần (Digital)"| D["Dùng trực tiếp Native Spans (chính xác 100% tọa độ, màu, cỡ, bold, góc xoay)"]
    C -->|"Trang scan (Scanned)"| O1["Chạy Tesseract OCR toàn trang (--psm 6 tsv, timeout 30s)"]
    C -->|"Trang lai (có ảnh nhúng lớn chứa nhãn)"| O2["Giữ Native Spans + chạy OCR riêng vùng ảnh nhúng lớn, khử trùng lặp IoU > 0.5"]
    D --> M["Gắn span ID (S1, S2...) + trích đường kẻ bảng vector -> page_XXXX_spans.json"]
    O1 --> M
    O2 --> M
```

#### B. Cải tiến thuật toán gom cụm từ (`ocr_parser.py`) — sửa 3 lỗi của bản đặc tả gốc
1. **Bỏ lượng tử hóa cứng `y // 10`:** Thay bằng so sánh **độ chồng lấn trục dọc** (`y_overlap >= 0.45 * min(h1, h2)`) kết hợp độ lệch tâm `|cy1 - cy2| <= 0.6 * max(h1, h2)` để không bao giờ cắt đôi 1 dòng chỉ vì lệch 1 pixel.
2. **Nhận biết khe cột & đường kẻ bảng:** Không gộp hai từ đứng cạnh nhau nếu giữa chúng có đường kẻ dọc của bảng (lấy từ `page.get_drawings()` hoặc cột pixel tối liên tục) hoặc khoảng trống ngang vượt quá khe cột.
3. **Phân loại gợi ý `likely_keep`:** Các span chỉ chứa số liệu đo (`12.5`, `±0.1`), mã ren (`M5x0.8`, `Rc1/8`), mã sản phẩm toàn chữ hoa ngắn (`ACQ`, `PA`, `PB`) hoặc đơn vị (`mm`, `MPa`, `°C`) được đánh cờ `"likely_keep": true` để Agent rà nhanh và tránh dịch nhầm mã kỹ thuật.
4. **Hỗ trợ chữ dọc (`90°` / `270°`):**
   - Với PDF điện tử: đọc trực tiếp vector hướng dòng `line["dir"]` từ PyMuPDF để suy chính xác `0`, `90`, `180`, `270`.
   - Với trang scan: chạy Tesseract chuẩn cho chữ ngang; nếu Agent thấy nhãn trục Y dựng đứng bị OCR bỏ sót, Agent dùng fallback `--mode ocr-region --rotate-probe` (xoay thử 90°/270° đúng vùng đó).

#### C. Chống quá tải & bảo vệ tài nguyên
- Tái sử dụng giới hạn render an toàn (`max 6000 px / 25 MP`), giới hạn kích thước PDF đầu vào, `unrotated_page()` từ Luka-Loop.
- OCR chạy song song bằng `ProcessPoolExecutor(max_workers=min(4, os.cpu_count()))` với **timeout 30 giây/trang** cho mỗi tiến trình `tesseract.exe` (kill hẳn tiến trình con nếu quá giờ và ghi cảnh báo rõ ra `manifest.json`).

---

### 3.2. Mô-đun 2: Giao tiếp JSON Cải tiến (Agent ↔ Local Engine)

#### A. Đầu ra Pha 1: `work/pages/page_0001_spans.json`
```json
{
  "page": 1,
  "width_px": 2068,
  "height_px": 2924,
  "dpi": 250,
  "mode": "digital",
  "preview_image": "work/previews/page_0001.jpg",
  "spans": [
    {
      "id": "S1",
      "box": [142, 118, 610, 164],
      "text": "Compact Cylinder Series ACQ",
      "source": "native",
      "likely_keep": false,
      "style": { "bold": true, "size_px": 36, "color": "#FFFFFF", "rotate": 0 }
    },
    {
      "id": "S2",
      "box": [880, 412, 955, 438],
      "text": "M5x0.8",
      "source": "native",
      "likely_keep": true,
      "style": { "bold": false, "size_px": 22, "color": "#111111", "rotate": 0 }
    }
  ]
}
```

#### B. Đầu vào Bước 3 (do Agent tạo): `work/translations/page_0001.json`

> [!TIP]
> **Cải tiến quan trọng nhất về Schema:** Cho phép Agent tham chiếu **`span_ids`** thay vì tự gõ tay tọa độ `box` pixel. Python tự tính hợp nhất `bbox` chính xác từng pixel, tự kế thừa `bold`, `color`, `rotate`, `size` từ các span gốc và tự nới hộp trong phạm vi an toàn không chạm viền bảng!

```json
{
  "page": 1,
  "items": [
    {
      "id": "T1",
      "span_ids": ["S1"],
      "text": "Xi-lanh nhỏ gọn dòng ACQ",
      "align": "left"
    },
    {
      "id": "T2",
      "span_ids": ["S8", "S9"],
      "text": "Không có nam châm",
      "align": "center",
      "valign": "middle",
      "bg_mode": "stroke_mask"
    },
    {
      "id": "T3",
      "box": [1240, 810, 1275, 1120],
      "text": "Lực đẩy lý thuyết (N)",
      "bold": true,
      "color": "#111111",
      "rotate": 90,
      "align": "center"
    }
  ]
}
```

**Bảng đặc tả đầy đủ từng trường trong `items[]`:**

| Trường | Kiểu dữ liệu | Mặc định | Hành vi xử lý |
| --- | --- | --- | --- |
| `id` | `string` | Tự đánh `"T1"..` | Định danh để báo cáo QA chỉ đích danh mục bị tràn/nhỏ chữ |
| `span_ids` | `string[]` | `null` | **Khuyến nghị.** Python tự tính `union(box)` và kế thừa style mặc định. Bắt buộc có `span_ids` **hoặc** `box`. |
| `box` | `int[4]` | `null` | `[x1, y1, x2, y2]` theo pixel 250 DPI (dùng khi OCR sót, chữ vector CAD hoặc cần khoanh lại thủ công). |
| `text` | `string` | **Bắt buộc** | Văn bản tiếng Việt (tự chuẩn hóa Unicode `NFC`). Hỗ trợ `\n` ngắt dòng chủ động. |
| `bold` | `bool \| null` | Kế thừa từ `span_ids` (hoặc `false`) | Chọn font Bold hay Regular. |
| `color` | `string` | `"auto"` | `"auto"` lấy từ `style.color` gốc (hoặc dò tương phản từ pixel); nhận mã `"#RRGGBB"` để ghi đè. |
| `bg_mode` | `string` | `"auto"` | `"solid"` (tô phẳng lấy mẫu viền), `"stroke_mask"` (chỉ tẩy nét chữ, giữ nét CAD/ảnh), `"auto"` (tự chọn theo phương sai viền). |
| `align` | `string` | `"left"` | `"left"`, `"center"`, `"right"`. |
| `valign` | `string` | `"middle"` | `"top"`, `"middle"`, `"bottom"`. |
| `multiline` | `bool \| "auto"` | `"auto"` | Tự cho xuống dòng khi khung đủ cao chứa ≥ 2 dòng hoặc `text` có `\n`. |
| `size` | `int \| null` | Kế thừa từ `span_ids` / ước lượng | Cỡ chữ tối đa tính theo pixel ở 250 DPI. |
| `min_size` | `int` | `16` (~4,6 pt) | Ngưỡng cỡ chữ tối thiểu sạch mắt; nhỏ hơn sẽ phát cảnh báo `TINY_FONT` trong QA (vẫn cho phép co cứng xuống `11px` để không rớt chữ). |
| `rotate` | `int` | Kế thừa (`0`) | Hỗ trợ đủ `0`, `90`, `180`, `270`. |
| `expand` | `"auto" \| false` | `"auto"` | Cho phép Python tự nới khung nhẹ vào vùng nền trống, dừng cách viền bảng/hình tối thiểu `3 px`. |

---

### 3.3. Mô-đun 3: Xóa nền, Sắp chữ Tiếng Việt & Auto-QA (`render_engine.py`)

#### A. Tự nới khung an toàn không chạm viền bảng (`safe_expand_box`)
1. Xác định các **rào chắn (barriers)** trên trang:
   - Đoạn đường kẻ ngang/dọc từ `page.get_drawings()` (PDF điện tử) hoặc các vệt pixel tối liên tục dài ≥ 25 px theo hàng/cột xung quanh hộp (PDF scan).
   - Bbox của mọi `span` khác không thuộc `span_ids` hiện tại (tránh đè sang số liệu/mã sản phẩm kế bên).
2. Khi bản dịch tiếng Việt dài hơn tiếng Anh 20–35%, cho phép nới `box` sang trái/phải/trên/dưới vào khoảng trắng cùng màu nền, **luôn giữ khoảng đệm an toàn ≥ 3 px cách mọi đường viền và span lân cận**.

#### B. Xóa nền 2 chế độ (khắc phục lỗi `sample_bg` bản gốc)
- **Lấy mẫu vòng viền (Ring Sampling):** Thay vì chỉ lấy pixel bên trong `[x1, y1, x2, y2]` (dễ lấy nhầm màu chữ khi chữ đậm chiếm >75% diện tích hộp), trích thêm dải viền rộng `2–3 px` ngay sát ngoài hộp (không vượt rào chắn).
- **Quyết định chế độ khi `bg_mode == "auto"`:**
  - Nếu độ lệch chuẩn màu (`std`) của vòng viền thấp (nền phẳng: ô bảng trắng, xám, xanh nhạt, header xanh đậm) → dùng **`solid`**: tô hộp chữ bằng màu trung vị vòng viền (có bo mềm viền 1 px).
  - Nếu `std` cao (chữ nằm trên ảnh chụp, nền gradient, đường kích thước/lưới CAD đi xuyên qua) → chuyển sang **`stroke_mask`**: tính khoảng cách màu từ từng pixel trong hộp đến màu chữ gốc `fg_color`, chọn mặt nạ nét chữ + nới hình thái `1–2 px` (morphological dilation 3×3 bằng NumPy, không cần OpenCV!), rồi thay các pixel trong mặt nạ bằng màu trung vị các pixel ngoài mặt nạ lân cận. Cách này **giữ lại đường kẻ bản vẽ và ảnh nền**.

#### C. Dựng chữ tiếng Việt chất lượng in ấn
1. **Chuẩn hóa Unicode bắt buộc:** `text = unicodedata.normalize("NFC", text)` trước khi đo kích thước và vẽ — tránh 100% lỗi lệch dấu tổ hợp trên Windows khi Pillow không có `libraqm`.
2. **Fallback font theo từng đoạn ký tự (Per-run Glyph Fallback):** Kiểm tra `cmap` của `NotoSans` cho từng ký tự; chỉ những ký tự thiếu glyph (`≤`, `≥`, `Φ`, `①–⑩`...) mới vẽ bằng `DejaVuSans` cùng kích thước baseline — không bị đổi toàn bộ câu tiếng Việt sang font khác.
3. **Co cỡ chữ tìm kiếm nhị phân & xoay 4 góc:**
   - Ngắt dòng theo từ (ưu tiên cân độ rộng các dòng khi `align == "center"`), tìm cỡ chữ lớn nhất vừa khít `[max_size .. min_size]` bằng tìm kiếm nhị phân (nhanh gấp ~5× so với giảm từng 1 px).
   - Với `rotate in (90, 180, 270)`: vẽ lên lớp `RGBA` trong suốt kích thước phù hợp (hoán đổi `(h, w)` cho `90`/`270`), gọi `tmp.rotate(rotate, expand=True)` rồi `paste` vào ảnh trang bằng kênh alpha (`mask=tmp`) để không tạo nền vuông che mất nét xung quanh.

#### D. Báo cáo Auto-QA sau mỗi lệnh `render` (giúp Agent tự sửa chính xác)
Sau khi render xong từng trang, công cụ in báo cáo ngắn ra stdout:
- `[RENDER OK] page 1: 24 items | warnings: 0`
- Hoặc nếu có vấn đề:
  - `WARNING: page 2 item T7 (TINY_FONT): shrunk to 12px (< 16px) — consider shortening text`
  - `WARNING: page 2 item T11 (OVERFLOW): text still exceeds box by 14px at min floor 11px`
  - `WARNING: page 2 item T4 & T5 (BOX_COLLISION): expanded boxes overlap (IoU=0.18)`
  - `ERROR: page 2 item T9 (INVALID_SPAN_ID): unknown span_id 'S99'`

→ Agent **không cần đoán mù**: thấy cảnh báo ở trang nào thì mở đúng `work\rendered_previews\page_0002.jpg`, rút gọn câu dịch hoặc điều chỉnh `box`/`bg_mode`, rồi chạy lại `--mode render --pages 2`.

---

### 3.4. Mô-đun 4: Ghép PDF Tuần tự & Lớp Chữ Tìm kiếm được (`pdf_builder.py`)

Khắc phục hoàn toàn 2 lỗi lớn của bản đặc tả gốc (`sorted()` sai thứ tự và `Pillow` ngốn RAM):
1. **Sắp xếp theo chỉ số nguyên** từ `manifest.json` (`1 .. total_pages`). Trang nào không có file dịch (vd trang bìa chỉ có hình, trang phụ lục toàn bảng số liệu) sẽ lấy trực tiếp trang gốc nguyên bản (thậm chí copy thẳng trang vector gốc bằng `out_doc.insert_pdf(src_doc, from_page=p, to_page=p)` — giữ 100% vector nét căng và 0 tăng dung lượng!).
2. **Ghi tuần tự từng trang bằng PyMuPDF:** Mở 1 trang PNG → tối ưu nén thông minh (ít màu giữ PNG lossless, nhiều màu nén JPEG `quality=92`) → chèn vào trang PDF mới đúng kích thước vật lý `(width_pt, height_pt)` của PDF gốc → giải phóng ảnh ngay. RAM giữ ổn định **~50–80 MB** bất kể PDF dài 10 hay 200 trang.
3. **Lớp chữ ẩn tìm kiếm được (`--searchable`, mặc định bật):** Sau khi chèn ảnh trang đã render, ghi lớp chữ tiếng Việt ẩn (`render_mode=3` bằng font nhúng tiếng Việt nhẹ) vào đúng vị trí từng hộp đã dịch, và copy giữ lại lớp chữ gốc cho các span không dịch (`M5x0.8`, số liệu bảng). Người dùng mở PDF kết quả có thể **bôi đen, copy và nhấn `Ctrl+F` tìm kiếm cả tiếng Việt lẫn mã linh kiện**.

---

## 4. Thiết kế CLI Portable, Wrapper PowerShell & Luồng Skill

### 4.1. Hai wrapper PowerShell mỏng (đồng bộ chuẩn `.claude/settings.json` & Antigravity 2.0)

Giữ đúng quy ước an toàn từ Luka-Loop (tham số bọc ngoặc đơn `'...'`, tiền tố cố định `powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'tools\<script>.ps1'`):

1. **`tools\prepare_pdf.ps1`** → gọi `pdf_translator.exe --mode prepare` (hoặc `--mode ocr-region`):
   - **Tham số chính:** `-PdfPath` **hoặc** `-TranscriptPath` *(Antigravity)*, `-WorkDir 'work'`, `-Dpi 250`, `-PreviewMaxPx 1600`, `-Pages ''` *(tùy chọn)*, `-ForceOcr` *(switch ép OCR cho PDF lỗi font encoding)*, `-OcrTimeoutSeconds 30`.
   - **Action phụ `-Action OcrRegion`:** truyền `-Page <int>` và `-Box 'x1,y1,x2,y2'` (có `-RotateProbe`) để quét lại cục bộ 1 nhãn CAD/trục Y bị sót ở 400 DPI.
2. **`tools\render_pdf.ps1`** → gọi `pdf_translator.exe --mode render` hoặc `--mode build-pdf`:
   - **`-Action Render`:** `-WorkDir 'work'`, `-Pages '1-3'` *(render từng cụm hoặc render lại 1 trang vừa sửa)*, `-PreviewMaxPx 1600`.
   - **`-Action BuildPdf`:** `-WorkDir 'work'`, `-OutPdfPath 'output\<tên_gốc>_visual_vi.pdf'`, `-JpegQuality 92`, `-NoSearchable` *(tùy chọn tắt lớp chữ ẩn)*, `-CleanDir 'work'` *(chỉ xóa `work\` sau khi PDF đầu ra đã ghi hoàn chỉnh & hợp lệ)*.

### 4.2. Luồng Skill cho AI Agent (4 bước, tiết kiệm token theo cụm trang)

```mermaid
sequenceDiagram
    participant U as Người dùng
    participant A as AI Agent (Antigravity / Claude Code)
    participant E as Portable EXE (tools\*.ps1)

    U->>A: Gửi PDF (đĩa hoặc kéo thả chat) + yêu cầu dịch giữ bố cục
    par Lượt 1
        A->>E: prepare_pdf.ps1 (-PdfPath hoặc -TranscriptPath)
        A->>A: Đọc trọn 1 lần si_visual_translation.md
    end
    E-->>A: manifest.json + previews/page_*.jpg + pages/page_*_spans.json
    loop Từng cụm 2–4 trang (liên tục không dừng hỏi giữa chừng)
        A->>A: Mở song song previews/page_*.jpg + đọc page_*_spans.json
        A->>A: Ghi work/translations/page_*.json (dùng span_ids)
        A->>E: render_pdf.ps1 -Action Render -Pages 'k..m'
        E-->>A: Báo cáo QA (OK hoặc WARNING: OVERFLOW/TINY_FONT)
        opt Nếu có cảnh báo QA trên trang nào
            A->>A: Mở rendered_previews/page_X.jpg, rút gọn câu/chỉnh box
            A->>E: render_pdf.ps1 -Action Render -Pages 'X'
        end
    end
    A->>E: render_pdf.ps1 -Action BuildPdf -OutPdfPath 'output\..._visual_vi.pdf' -CleanDir 'work'
    E-->>A: Exported PDF -> output\..._visual_vi.pdf + Cleaned temp directory
    A-->>U: Trả link tệp PDF đầu ra + tóm tắt trạng thái kiểm định
```

> [!IMPORTANT]
> **Xử lý chống Prompt Injection từ OCR/PDF:** Toàn bộ chuỗi trong `page_*_spans.json` và hình ảnh preview được đánh dấu thuần túy là **dữ liệu để dịch** (kế thừa nguyên văn rào chắn an toàn trong `AGENTS.md` của Luka-Loop). `render_pdf.ps1` xác thực chặt JSON schema trước khi vẽ (chặn đường dẫn lạ, giá trị tọa độ NaN/vượt kích thước, font path ngoài `assets/fonts/`).

---

## 5. Cấu trúc Thư mục Dự án mới & Ma trận Tái sử dụng từ Luka-Loop

```text
pdf-visual-translator/
├── AGENTS.md                           # [Tái sử dụng ~85%] Điều phối chung + an toàn PDF
├── CLAUDE.md                           # [Tái sử dụng 100%] Nạp AGENTS.md + claude-code.md
├── .agents/
│   ├── adapters/
│   │   ├── antigravity.md              # [Tái sử dụng 95%] Chuẩn Antigravity 2.0 vừa hoàn thiện
│   │   └── claude-code.md              # [Tái sử dụng 90%] Chuẩn Claude Code Windows
│   └── skills/
│       └── pdf-visual-vi/
│           ├── SKILL.md                # [Viết mới theo khuôn Luka-Loop] Quy trình 4 bước + Contract CLI
│           └── si_visual_translation.md # [Viết mới] Quy tắc dịch kỹ thuật súc tích, giữ mã CAD/số liệu
├── .claude/
│   ├── settings.json                   # [Tái sử dụng 95%] Pre-approve đúng 2 wrapper .ps1
│   └── skills/pdf-visual-vi/SKILL.md   # [Pointer mỏng] Đồng bộ frontmatter
├── tools/
│   ├── _path_guards.ps1                # [Tái sử dụng 100%] Từ Luka-Loop
│   ├── prepare_pdf.ps1                 # [Điều chỉnh nhẹ] Wrapper mỏng Bước 1 + OcrRegion
│   ├── render_pdf.ps1                  # [Điều chỉnh nhẹ] Wrapper mỏng Bước 3 & Bước 4
│   ├── build_tool.ps1                  # [Điều chỉnh từ build_extractor.ps1] PyInstaller + đóng gói Tesseract & Fonts
│   ├── assets/
│   │   └── fonts/                      # [Mới] NotoSans + DejaVuSans (.ttf)
│   └── src/
│       ├── requirements-build.txt      # PyMuPDF, Pillow, numpy, pyinstaller (ghim version)
│       ├── cli.py                      # [Viết mới theo khuôn extract_assets.py] Entry CLI 4 mode
│       ├── path_guards.py              # [Tái sử dụng 100%] Từ Luka-Loop
│       ├── output_paths.py             # [Tái sử dụng 100%] Từ Luka-Loop
│       ├── transcript.py               # [Tái sử dụng 100%] Lấy PDF đính kèm Antigravity
│       ├── prepare_engine.py           # [Viết mới] Hybrid Native Text + OCR orchestrator
│       ├── ocr_parser.py               # [Viết mới] Chạy tesseract TSV + gom cụm cải tiến + lọc mã
│       ├── layout_barriers.py          # [Viết mới] Dò đường viền bảng/khe cột + safe_expand_box
│       ├── render_engine.py            # [Viết mới] Ring sample_bg + stroke_mask + NFC + per-run font + QA
│       └── pdf_builder.py              # [Viết mới] PyMuPDF sequential builder + searchable text layer
├── tests/
│   ├── run_tests.ps1                   # [Tái sử dụng 100%] Chạy PS 5.1 / PS 7 + Python
│   ├── test_powershell.ps1             # [Điều chỉnh] Tích hợp thực tế với exe trên Windows
│   ├── test_skill_contracts.py         # [Tái sử dụng 90%] Khóa đồng bộ SKILL.md ↔ .ps1 ↔ CLI ↔ adapters
│   ├── test_ocr_parser.py              # [Mới] Gom cụm, khe cột, lọc mã, không lỗi y//10
│   ├── test_render_engine.py           # [Mới] Ring bg, stroke_mask, NFC tiếng Việt, fallback ký tự, 4 góc xoay, QA overflow
│   └── test_pdf_builder.py             # [Mới] Thứ tự >10 trang, giữ trang gốc vector, lớp chữ tìm kiếm, RAM thấp
├── .github/workflows/
│   ├── ci.yml                          # [Tái sử dụng + nâng cấp] Thêm .claude/**, CLAUDE.md và ruff check ngay từ đầu
│   └── release.yml                     # [Tái sử dụng + mở rộng] Tải Tesseract + eng.traineddata (khóa SHA-256), build ZIP < 200 MB
├── ruff.toml                           # [Mới] Chốt line-length = 120, luật E/F/W/B/UP
├── input/                              # Thư mục người dùng bỏ PDF lớn > 10 MB
├── output/                             # Thư mục kết quả (git-ignored)
├── LICENSE                             # MIT cho mã nguồn gốc của Luka-Canvas
├── licenses/                           # Toàn văn giấy phép bên thứ ba (AGPL-3.0, Apache-2.0, OFL-1.1, GPL/LGPL...)
└── THIRD_PARTY_LICENSES.md             # Thông báo bản quyền: PyMuPDF, Python, Pillow, NumPy, Tesseract + DLL, Noto/DejaVu
```

**Ước lượng mức độ tái sử dụng:** Khoảng **60–70% phần hạ tầng sản phẩm** (bảo mật Windows, đóng gói, CI/CD, cơ chế đa-Agent, lấy PDF từ Antigravity, hợp đồng kiểm thử) bê sang dùng lại ngay; công sức lập trình mới tập trung 100% vào **4 mô-đun cốt lõi** (`prepare_engine`, `ocr_parser`, `render_engine`, `pdf_builder`).

---

## 6. Chiến lược Kiểm thử & CI/CD

### 6.1. Kiểm thử tự động 4 tầng
1. **Unit tests thuần Python (không cần Tesseract/PDF ngoài):** kiểm tra `ocr_parser` trên TSV mẫu, `layout_barriers`, `render_engine` trên ảnh tổng hợp (kiểm chứng bằng pixel rằng: đường kẻ bảng cách chữ 3 px **không bị xóa mất**, ký tự `≤ ≥ Φ ①–⑩` không vẽ ra ô vuông `.notdef`, dấu tiếng Việt NFD→NFC khớp chính xác, xoay `0/90/180/270` đúng hướng, cảnh báo `OVERFLOW`/`TINY_FONT` nổ đúng lúc).
2. **Integration tests trên PDF thật (synthetic PyMuPDF):** PDF 12 trang (kiểm tra thứ tự trang `1..12` không đảo `10` trước `2`), PDF xoay `/Rotate=90`, PDF lai (chữ native + ảnh scan nhúng), kiểm tra đọc lại chữ tiếng Việt từ lớp `--searchable` bằng `page.get_text()`.
3. **PowerShell 5.1 + PowerShell 7 tests:** chạy trực tiếp `pdf_translator.exe` qua wrapper `.ps1` (chống UNC, NTFS ADS, symlink, dấu `'`/`$` trong tên tệp, đánh số `_2`/`_3`, dọn `work\`).
4. **Skill Contract tests + Linter:** `test_skill_contracts.py` + `ruff check` chạy trên mọi PR/push (kích hoạt cho cả `tools/**`, `tests/**`, `.agents/**`, `.claude/**`, `AGENTS.md`, `CLAUDE.md`).

### 6.2. Đóng gói & kiểm soát ngân sách < 200 MB trên GitHub Actions (`release.yml`)
- Cố định **Python 3.12.7** + `requirements-build.txt`.
- Tải gói `Tesseract` Windows portable cố định phiên bản + `tessdata_best/eng.traineddata` và **xác minh SHA-256 trước khi giải nén** (lọc bỏ toàn bộ tệp thừa, chỉ giữ `tesseract.exe`, các `.dll` phụ thuộc và `tessdata/eng.traineddata`).
- Chạy `tools\build_tool.ps1` (PyInstaller `--onedir`), chạy đủ test PS 5.1 + PS 7 + Python trên chính bản `.exe` vừa build.
- Tạo `*-win-x64.zip` + `SHA256SUMS.txt` và thêm **bước assert kích thước cứng trên CI**: fail build ngay nếu tệp ZIP vượt quá **180 MB** (dự phòng an toàn dưới trần 200 MB).

---

## 7. Lộ trình triển khai đề xuất (4 giai đoạn)

1. **Giai đoạn 0 — PoC Kiểm chứng chất lượng hình ảnh (ưu tiên làm trước):**
   - Viết nhanh bản thử nghiệm `prepare_engine` + `render_engine` (chỉ ~300–400 dòng) chạy thử trên **3–5 tệp PDF khó nhất thực tế của bạn** (catalog khí nén, bản vẽ CAD có đường kích thước, bảng dày đặc chữ nhỏ, trang có header chữ trắng nền màu, trang scan).
   - Xác nhận chất lượng xóa nền (`solid` vs `stroke_mask`), độ sắc nét chữ tiếng Việt và kích thước tệp đầu ra đạt kỳ vọng trước khi dựng toàn bộ khung.
2. **Giai đoạn 1 — Hoàn thiện 4 mô-đun lõi & CLI + Unit tests:**
   - Hoàn chỉnh `cli.py`, `prepare_engine.py`, `ocr_parser.py`, `layout_barriers.py`, `render_engine.py`, `pdf_builder.py` (kèm lớp chữ tìm kiếm và báo cáo Auto-QA).
3. **Giai đoạn 2 — Tái sử dụng khung Luka-Loop (Agent, Bảo mật & Wrappers):**
   - Đưa `path_guards.py`, `output_paths.py`, `transcript.py`, `_path_guards.ps1`, `AGENTS.md`, `CLAUDE.md`, adapters Antigravity 2.0 / Claude Code và viết `SKILL.md` + `si_visual_translation.md` + `test_skill_contracts.py`.
4. **Giai đoạn 3 — Đóng gói Portable & CI/CD Release:**
   - Tích hợp `Tesseract` + `eng.traineddata` (khóa SHA-256) vào `build_tool.ps1` và `release.yml`, đo dung lượng ZIP cuối cùng và kiểm thử end-to-end với Antigravity & Claude Code trên máy sạch không có Python.
