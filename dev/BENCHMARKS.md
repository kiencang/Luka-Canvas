# Benchmark hồi quy của Luka-Canvas

Tệp này là **quy trình và mục lục** benchmark, dùng để biết mỗi thay đổi trong `tools\src\` có thật sự cải tiến hay không. Chỉ dành cho việc **phát triển công cụ** (xem [DEVELOPMENT.md](DEVELOPMENT.md)); khi dịch tài liệu thì không đọc tệp này.

Công cụ duy nhất là **`dev\bench.py`** (`run` và `compare`). Nguyên tắc: **chỉ so hai phiên bản mã trên cùng một dữ liệu vào**, đo nhiều tầng thay vì chỉ kiểu chữ, và xem bằng mắt **mọi** vùng ảnh thay đổi chứ không chọn vài chỗ.

## 1. Chỗ lưu

```text
no-upload-dev\bench\                 # cục bộ, bị gitignore, giữ lâu dài (không dùng work\ hay output\)
  suite-core\<tài liệu>\             # dữ liệu vào bộ core (trừ JIS): prepare bằng 690842b + translations\ (đóng băng)
  suite-multi\t01..t11, t06b         # dữ liệu vào bộ native (t01 t02 t04 t05 t07 t09) và bộ multi cũ (đóng băng)
  jis-acq\JIS-Cylinder-ACQ-Series-test.pdf
  jis-acq\work_690842b\              # dữ liệu vào JIS của bộ core và bộ jis (đóng băng, prepare bằng 690842b)
no-upload-dev\test-pdf-core\         # PDF gốc của bộ core + SOURCES.md (nguồn tải, trang được chọn)
  jis-acq\work\                      # dữ liệu cũ (prepare b49978d), chỉ để tra lịch sử
  results\<bộ>_<commit>\             # kết quả CHÍNH THỨC: meta.json, metrics.json, snap\ (ảnh trang)
  results\legacy\                    # kết quả của bộ đo cũ (dev/layout_metrics.py, đã gỡ) — không so với kết quả mới
  scratch\                           # lần chạy trên cây làm việc chưa commit, nhãn tự đặt, báo cáo compare
dev\benchmarks\<bộ>_<commit>.json    # bản sao meta + metrics của kết quả chính thức (có trong git)
dev\benchmarks\legacy\               # số liệu của bộ đo cũ
dev\bench_expectations.json          # các kiểm tra đạt/không đạt (lỗi đã sửa không được quay lại)
```

`run` tự quyết định chỗ ghi: mã **đã commit và sạch** (`tools\src` không có thay đổi) mà không đặt `--label` → `results\<bộ>_<commit>\`; mọi trường hợp khác → `scratch\`. Kết quả chính thức **không bao giờ bị ghi đè**.

## 2. Các bộ dữ liệu

**Bộ chính là `core`.** Mọi thay đổi trong `tools\src\` phải chạy `core`; `native` là bộ phụ để bắt hồi quy trên PDF chữ gốc đơn giản hơn.

| Bộ | Tài liệu | Thư mục đo |
| :-- | :-- | :-- |
| `core` | 23 trang khó, dịch **đầy đủ mọi chữ cần dịch** (xem bảng dưới) | `jis-acq\work_690842b` + `suite-core\{airtac,misumi,hiwin,mindman,nasa,jhf}` |
| `native` | 14 trang PDF chữ gốc, bản dịch phủ gần hết trang: t01 Festo (3, 8, 10), t02 AutomationDirect T1H (5, 9, 13), t04 Omron G5 (6, 10, 13), t05 SureServo (4, 15), t07 Infineon (4, 10), t09 Bucher HDS06 (17) | `suite-multi\t01 t02 t04 t05 t07 t09` |
| `jis` | 14 trang JIS của `core`, để chạy nhanh khi sửa riêng phần OCR/CAD | `jis-acq\work_690842b` |

Các trang của `core` và lý do chọn (tiêu chí: bản vẽ CAD dày, bảng nhiều tầng, chữ là đường cong vector, scan có lớp OCR cũ, nhãn xoay; không chọn trang chữ đơn giản mà công cụ khác tách dễ):

| Thư mục | Trang | Loại | Điểm khó |
| :-- | :-- | :-- | :-- |
| `jis` | 1–14 | Chữ là đường cong vector → OCR | Bảng dày, bản vẽ CAD, đường kẻ bảng OCR thành `\|`, hai ô gộp thành một từ |
| `airtac` | 3, 9 | p3: scan có lớp OCR cũ; p9: vector → OCR | Ô bảng bị OCR gộp (`size(mm) size(mm)`), danh sách đánh số, nhãn CAD lặp (`Thru.hole`, `C+Stroke`) |
| `misumi` | 2 | Chữ gốc, 998 vùng chữ | Trang đôi cực dày: bảng giá, bảng mã nhiều tầng, chữ 12–15px, ô bị gộp trong lớp chữ gốc (`Nominal Thread Dia. Threaded`), ký hiệu font biểu tượng dính vào chữ |
| `hiwin` | 15 | Chữ gốc | Bảng kích thước tiêu đề 4 tầng, chỉ số dưới (H₁, K₂) bị tách |
| `mindman` | 1 | Chữ gốc | Bản vẽ CAD kỹ thuật, khung tên ô hẹp |
| `nasa` | 23, 54 | Scan có lớp OCR cũ | p23: chú thích ảnh chụp; p54: biểu đồ có nhãn trục xoay 90°, nhãn vùng trên nền chấm, 3 nhãn chéo không dịch được (công cụ chỉ xoay 90°/270°), lớp OCR cũ toàn rác |
| `jhf` | 9, 42 | Chữ gốc, nhãn CAD là đường cong vector | p42: ~18 nhãn CAD không có trong lớp chữ, phải lấy bằng `OcrRegion` rồi khai báo `box` |

Đặc điểm cần nhớ khi đọc số:
- Bản dịch `core` đã phủ hết chữ cần dịch, nên `untranslated_spans` chỉ còn logo, đơn vị (`inch`, `[inch]`) và chữ trên ảnh icon. Chỉ số này tăng là có lỗi thật.
- `manual_boxes` của `core` cao vì nhiều nhãn không có trong lớp chữ (JHF p42, NASA p54, ô gộp). Công cụ tự nhận ra được các nhãn này thì chỉ số giảm; đó là một hướng cải tiến đo được.
- Ảnh render của `core` có những chỗ chưa đẹp do chính công cụ (nhãn khung tên Mindman bị nén, nền chấm NASA p54 bị tô phẳng, dải nền tiêu đề JHF tràn xuống dưới). Đó là mục tiêu cải tiến, không sửa bằng tay trong bản dịch.

## 3. Chỉ số

Mỗi trang được đo 4 tầng. "Hướng": ↓ thấp hơn là tốt, ↑ cao hơn là tốt, – chỉ để tham khảo. "Ngưỡng": chênh lệch nhỏ hơn hoặc bằng được coi là nhiễu (`~`).

| Tầng | Chỉ số | Ý nghĩa | Hướng | Ngưỡng |
| :-- | :-- | :-- | :-: | --: |
| prepare | `spans` | số vùng chữ | – | |
| prepare | `rule_crossing_spans` | vùng chữ (≥3 ký tự, không phải nhiễu) bị một đường kẻ dọc cắt qua giữa: hai ô bảng bị gộp | ↓ | 0 |
| prepare | `pipe_spans` | vùng chữ chứa `\|` (đường kẻ OCR thành chữ) | ↓ | 0 |
| prepare | `noise_spans` | vùng nhiễu OCR | – | |
| prepare | `ocr_conf` | độ tin cậy OCR trung bình | ↑ | 0.5 |
| render | `items` | số mục được vẽ | – | |
| render | `shrunk` | mục vẽ nhỏ hơn 80% cỡ gốc | ↓ | 0 |
| render | `cohort_spread` | độ chênh cỡ chữ trong nhóm cùng cỡ gốc | ↓ | 0.02 |
| render | `family_mix` | nhóm trộn font thường/hẹp | ↓ | 0 |
| render | `OVERFLOW`, `TINY_FONT`, `BOX_COLLISION`, `OUT_OF_BOUNDS` | số mục bị cảnh báo | ↓ | 0 |
| render | `errors` | lỗi khai báo (`GROUP_SPREAD`, `INVALID_SPAN_ID`...) | ↓ | 0 |
| render | `untranslated_spans` | **số vùng chữ** gốc còn tiếng Anh (không phải số trang) | ↓ | 0 |
| render | `outside_changed_px` | điểm ảnh bị đổi **ngoài mọi khung dịch** (+4px): phần trang không dịch phải giữ nguyên | ↓ | 50 |
| pdf | `pdf_chars`, `pdf_nul`, `pdf_pipes` | ký tự trong lớp chữ tìm kiếm, ký tự NUL, `\|` lọt vào | –, ↓, ↓ | 0 |
| công sức | `manual_boxes` | mục dùng `box` không có `span_ids` (người dịch phải tự vẽ khung) | ↓ | 0 |
| công sức | `repeat_items` | mục sinh từ quy tắc `repeat` | – | |

Giới hạn đã biết của các chỉ số:
- `rule_crossing_spans` trên PDF chữ gốc (native) có báo nhầm, ví dụ chữ kích thước trên bản vẽ đè lên đường gióng; trên trang OCR thì gần như toàn là lỗi thật.
- `shrunk` và `cohort_spread` chỉ tính mục có `span_ids`. Đổi một mục từ `box` sang `span_ids` có thể làm chúng nhích lên dù trang đẹp hơn.
- Cảnh báo do chính công cụ phát ra: khi sửa ngưỡng cảnh báo thì chỉ số đổi mà chất lượng không đổi. Ghi rõ điều đó trong ghi chú khi gặp.
- Chưa đo được mực chữ Anh còn sót bên trong khung đã xóa (khó tách khỏi chữ Việt vẽ đè); phần này vẫn dựa vào ảnh ghép.
- `outside_changed_px` = 8 ở t08 trang 1 của bộ `multi` cũ (có từ trước 690842b): dấu thanh của dòng đầu mục `d` nhô lên trên khung khoảng 5px.

## 4. Kiểm tra đạt/không đạt (`dev\bench_expectations.json`)

Mỗi lỗi đã sửa thành một kiểm tra: `span_exists`, `no_span_regex`, `item_min_size` (chữ + điểm gần + cỡ tối thiểu), `max_metric`. Trang `*` nghĩa là phải đúng trên mọi trang. Trường `note` ghi lỗi gốc và commit sửa. `compare` đánh dấu **REGRESSED** khi một kiểm tra từng đạt nay hỏng.

## 5. Quy trình bắt buộc khi sửa `tools\src\`

1. **Trước khi sửa:** ghi giả thuyết, chỉ số mục tiêu (phải tốt lên) và chỉ số bảo vệ (không được xấu đi). Nếu là lỗi cụ thể, thêm kiểm tra vào `bench_expectations.json` trước (nó phải hỏng trên mã cũ).
2. **Mốc:** dùng kết quả chính thức của commit HEAD. Nếu chưa có thì tạo: `python dev\bench.py run --suite <bộ>` (cây sạch) hoặc `python dev\bench.py run --suite <bộ> --rev HEAD` (khi đang có thay đổi chưa commit; mã HEAD chạy trong worktree tạm). Không so với một dòng cũ trong bảng.
3. **Ứng viên:** sửa mã, chạy `python dev\bench.py run --suite <bộ>` (cây bẩn, nên tự vào `scratch\<bộ>_<commit>-dirty`; thêm `--force` để chạy lại).
4. **So:** `python dev\bench.py compare no-upload-dev\bench\results\<bộ>_<HEAD> no-upload-dev\bench\scratch\<bộ>_<HEAD>-dirty`. Lệnh từ chối so nếu dữ liệu vào khác nhau. Báo cáo `report.md` nằm trong `scratch\compare_...\`.
5. **Xem bằng mắt toàn bộ** `scratch\compare_...\regions\*.png` (trên = trước, dưới = sau) và điền nhận xét cho từng trang ở cuối `report.md`.
6. **Chỉ chấp nhận khi:** chỉ số mục tiêu tốt lên vượt ngưỡng, không chỉ số nào `WORSE` (hoặc có lý do ghi trong nhận xét), không kiểm tra nào REGRESSED, `outside_changed_px` không tăng, và mọi vùng ảnh thay đổi đã xem là tốt hơn hoặc trung tính. Mã thoát của `compare` khác 0 khi có `WORSE` hoặc REGRESSED.
7. **Sau khi commit:** chạy `python dev\bench.py run --suite <bộ>` để tạo kết quả chính thức cho commit mới, sao sang `dev\benchmarks\<bộ>_<commit>.json` (gồm `meta` + metrics), thêm một dòng vào bảng mục 7 kèm tóm tắt `compare`.
8. Sửa prepare (`ocr_parser`, `prepare_engine`, `layout_barriers`...): thêm `run --prepare` cho cả hai phiên bản (prepare lại từ PDF gốc, chỉ đo tầng prepare, không cần bản dịch) rồi `compare` hai kết quả `_prep`.

## 6. Đổi dữ liệu vào (đổi mốc)

Khi buộc phải đổi dữ liệu vào (prepare mới làm đổi ID vùng chữ, sửa bản dịch, thêm tài liệu):
- Tạo thư mục dữ liệu mới, **không sửa thư mục cũ** (ví dụ `jis-acq\work_690842b`), rồi cập nhật `SUITES` trong `dev\bench.py`.
- Chạy **cả mã cũ** (`--rev <commit trước>`) lẫn mã mới trên dữ liệu mới để có cặp so sánh cùng dữ liệu. Ghi vào bảng là "đổi mốc", không nối tiếp các dòng trước.
- Mỗi kết quả lưu `input_hash` theo từng thư mục; hai kết quả khác `input_hash` thì không được đặt cạnh nhau như so sánh tiến bộ.

## 7. Kết quả chính thức (bộ đo `dev\bench.py`)

### 7.1 Đổi mốc 2026-12-03: bộ chính `core`, bộ phụ `native`

Từ đây mọi thay đổi so trên `core` (bắt buộc) và `native` (bộ phụ). Bộ `multi` ngừng dùng: 16/19 trang của nó là PDF chữ gốc dễ tách, hai trang scan là danh mục phụ tùng dài không có bản vẽ, nhiều trang chỉ có 1–5 mục dịch nên không chứng minh được tiến bộ. Các dòng `multi_*` ở 7.2 chỉ để tra cứu, không so với `core`/`native`.

| Kết quả | rule_cross | shrunk | spread | mix | OVERFLOW | TINY | errors | untransl. | outside_px | pdf_pipes | manual_box | Kiểm tra |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: | :-: |
| `core_dd6b5f1` (v0.3.0) | 200 | 12 | 0.134 | 26 | 1 | 15 | 0 | 43 | 131 | 2 | 48 | 7/10 |
| `core_690842b` | 200 | 8 | 0.120 | 26 | 0 | 5 | 0 | 43 | 114 | 2 | 48 | 10/10 |
| `native_dd6b5f1` (v0.3.0) | 57 | 0 | 0.065 | 12 | 0 | 0 | 8 | 46 | 0 | 4 | 0 | 2/2 |
| `native_690842b` | 57 | 0 | 0.065 | 12 | 0 | 0 | 8 | 46 | 0 | 4 | 0 | 2/2 |

| Kết quả (tầng prepare) | spans | rule_cross | pipe_spans | noise | ocr_conf | Kiểm tra |
| :-- | --: | --: | --: | --: | --: | :-: |
| `core_dd6b5f1_prep` (v0.3.0) | 7807 | 212 | 58 | 1092 | 80.52 | 2/6 |
| `core_690842b_prep` | 7796 | 200 | 2 | 1065 | 80.52 | 6/6 |

- `compare core_dd6b5f1 → core_690842b`: 13 trang đổi ảnh, 12 chỉ số trang tốt lên, 1 xấu đi (`misumi/p2 family_mix` 6 → 7: một mục trong nhóm chuyển sang font hẹp do nén ngang, chữ đọc rõ hơn). Đã xem cả 25 vùng ảnh: JIS như mục 7.2; Misumi chữ 12–15px trong bảng to và rõ hơn; HIWIN, AirTAC p9 ghi chú/đơn vị lớn hơn, gần cỡ gốc; NASA p54, JHF trung tính.
- `compare` tầng prepare: 18 chỉ số tốt lên, 1 xấu đi (JIS p11 `rule_crossing_spans` 15 → 16, đã biết ở 7.2).
- `native`: 4 trang đổi ảnh vài px, chỉ số giữ nguyên. 8 lỗi khai báo nằm ở t04 trang 6 (bản dịch cũ, cố ý giữ để đo; trước đây ghi nhầm là t06b).
- `pdf_pipes`/`pipe_spans` = 2 trên `core` là dấu `|` thật trong chân trang JHF, nên kiểm tra cấm `|` chỉ áp cho `jis/*`.

Điểm yếu `core` lộ ra, theo thứ tự nên làm (mỗi mục đo được bằng chỉ số đã có):
1. **Ô bảng gộp trong một vùng chữ** (`rule_crossing_spans` 200): JIS 125 (OCR đọc hai ô thành một từ), JHF p9 56 (lớp chữ gốc gộp nhiều ô của bảng ren), Misumi 16. Lớp chữ tìm kiếm chứa chuỗi gộp sai và người dịch phải tự vẽ `box`.
2. **Nhãn không có trong lớp chữ** (`manual_boxes` 48): JHF p42 18 nhãn CAD đường cong vector trên trang chữ gốc (prepare không OCR phần vector trên trang `digital`), NASA p54 5 nhãn (lớp OCR cũ toàn rác), Misumi 6 ô gộp.
3. **Trang scan có lớp OCR cũ bị coi là `digital`** (NASA, AirTAC p3): công cụ dùng lớp chữ cũ thay vì OCR lại, nên nhãn trục xoay và nhãn trong biểu đồ thành rác.
4. **Đổi điểm ảnh ngoài khung** (`outside_changed_px` 114): NASA p54 56, NASA p23 33, Mindman 25 (dấu thanh nhô khỏi khung và nền scan bị tô).
5. Không đo được bằng số: nền chấm NASA p54 bị tô phẳng, 3 nhãn chéo NASA p54 không dịch được (chỉ xoay 90°/270°), một nhãn `C+Stroke` trên AirTAC p9 không có trong lớp chữ nên bị sót, dải nền tiêu đề JHF tràn xuống dưới banner.

### 7.2 Mốc đầu của bộ đo mới (bộ `jis` và `multi` cũ)

Cả bốn dòng dùng cùng dữ liệu vào của từng bộ.

| Kết quả | rule_cross | shrunk | spread | mix | OVERFLOW | TINY | errors | outside_px | pdf_pipes | manual_box | Kiểm tra |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: | :-: |
| `jis_dd6b5f1` (v0.3.0) | 125 | 7 | 0.143 | 16 | 1 | 7 | 0 | 17 | 0 | 16 | 7/10 |
| `jis_690842b` | 125 | 6 | 0.131 | 15 | 0 | 2 | 0 | 0 | 0 | 16 | 10/10 |
| `multi_dd6b5f1` (v0.3.0) | 58 | 0 | 0.062 | 13 | 0 | 0 | 8 | 8 | 4 | 0 | 2/2 |
| `multi_690842b` | 58 | 0 | 0.062 | 13 | 0 | 0 | 8 | 8 | 4 | 0 | 2/2 |

- `jis_dd6b5f1 → jis_690842b`: 7 trang đổi ảnh, 9 chỉ số tốt lên, 0 xấu đi; đã xem ảnh ghép (trang 4: `A+Hành trình` không còn tràn đè đường gióng; trang 8: `Đệm cao su` to hơn). `rule_crossing_spans` không đổi vì đo trên dữ liệu vào đóng băng; phần sửa prepare của 690842b đo bằng `--prepare` (vùng chứa `|` 56 → 0 khi prepare lại).
- `multi_dd6b5f1 → multi_690842b`: 4 trang đổi ảnh vài px, chỉ số giữ nguyên.

Tầng prepare (`run --prepare`, prepare lại PDF gốc của `jis`):

| Kết quả | spans | rule_cross | pipe_spans | noise | ocr_conf | Kiểm tra |
| :-- | --: | --: | --: | --: | --: | :-: |
| `jis_dd6b5f1_prep` (v0.3.0) | 5269 | 137 | 56 | 1042 | 79.98 | 2/6 |
| `jis_690842b_prep` | 5258 | 125 | 0 | 1015 | 79.98 | 6/6 |

- `compare`: 18 chỉ số trang tốt lên, **1 xấu đi**: trang 11 `rule_crossing_spans` 15 → 16. Ô nhiều số `2.80/2.65/2.51/2.39|1.92/1.61` trước được cắt đúng tại đường kẻ vector; cách cắt mới ước lượng vị trí `|` theo tỉ lệ ký tự nên ranh giới lệch. Hồi quy nhỏ có thật, thuộc lỗi mở bên dưới.
- **Lỗi mở lớn nhất mà bộ đo mới lộ ra:** 125 vùng chữ trên `jis` bị đường kẻ bảng cắt qua giữa mà không có `|`, vì Tesseract đọc hai ô thành **một từ** (`53.525` = 53.5 | 25, `4245` = 42 | 45, `116.3/165.3`). Ảnh render không lộ lỗi (số giữ nguyên điểm ảnh gốc), nhưng lớp chữ tìm kiếm chứa số sai.

## 8. Lịch sử bộ đo cũ

Trước 690842b, số liệu đo bằng `dev/layout_metrics.py` (đã gỡ). Bộ đo đó chỉ có kiểu chữ và số cảnh báo, đếm `UNTRANSLATED_HINT` theo trang, và các dòng của nó không cùng dữ liệu vào. Kết quả nằm ở `results\legacy\` và `dev\benchmarks\legacy\`, chỉ để tra cứu, **không so với bảng mục 7**. Tóm tắt các mốc cũ trên `multi`: 49db2f9 → 56b739b → 91ab525 → b49978d giảm mục co nhỏ 8 → 0, `TINY_FONT` 5 → 0, độ chênh 0.119 → 0.062. `results\legacy\jis_v0.2.2\` giữ hai PDF dịch cũ không còn JSON dịch (lớp chữ có 29–32 ký tự NUL, bản hiện tại 0).
