# Benchmark hồi quy của Luka-Canvas

Tệp này là **quy trình và mục lục** benchmark, dùng để biết mỗi thay đổi trong `tools\src\` có thật sự cải tiến hay không. Chỉ dành cho việc **phát triển công cụ** (xem [DEVELOPMENT.md](DEVELOPMENT.md)); khi dịch tài liệu thì không đọc tệp này.

Công cụ duy nhất là **`dev\bench.py`** (`run` và `compare`). Nguyên tắc: **chỉ so hai phiên bản mã trên cùng một dữ liệu vào**, đo nhiều tầng thay vì chỉ kiểu chữ, và xem bằng mắt **mọi** vùng ảnh thay đổi chứ không chọn vài chỗ.

## 1. Chỗ lưu

```text
no-upload-dev\bench\                 # cục bộ, bị gitignore, giữ lâu dài (không dùng work\ hay output\)
  suite-core\<tài liệu>\             # dữ liệu vào bộ core (trừ JIS): prepare bằng 690842b + translations\ (đóng băng);
                                     # nasa-r4 prepare bằng v0.6.0 (mốc r4), army08/army11 chép từ suite-multi\t08, t11
  suite-multi\t01..t11, t06b         # dữ liệu vào bộ native (t01 t02 t04 t05 t07 t09) và bộ multi cũ (đóng băng)
  jis-acq\JIS-Cylinder-ACQ-Series-test.pdf
  jis-acq\work_690842b\              # dữ liệu vào JIS của bộ core và bộ jis (đóng băng, prepare bằng 690842b)
  required\<đường dẫn thư mục>\       # ĐÁP ÁN: vùng bắt buộc phải dịch của từng trang (page_XXXX.json), ngoài thư mục đóng băng
no-upload-dev\test-pdf-core\         # PDF gốc của bộ core + SOURCES.md (nguồn tải, trang được chọn)
  jis-acq\work\                      # dữ liệu cũ (prepare b49978d), chỉ để tra lịch sử
  results\<bộ>_<commit>\             # kết quả CHÍNH THỨC: meta.json, metrics.json, snap\ (ảnh trang)
  results\legacy\                    # kết quả của bộ đo cũ (dev/layout_metrics.py, đã gỡ) — không so với kết quả mới
  scratch\                           # lần chạy trên cây làm việc chưa commit, nhãn tự đặt, báo cáo compare
dev\benchmarks\<bộ>_<commit>.json    # bản sao meta + metrics của kết quả chính thức (có trong git)
dev\benchmarks\legacy\               # số liệu của bộ đo cũ
dev\bench_expectations.json          # các kiểm tra đạt/không đạt (lỗi đã sửa không được quay lại)
```

`run` tự quyết định chỗ ghi: mã **đã commit và sạch** (`tools\src` không có thay đổi) mà không đặt `--label` → `results\<bộ>[-<tag>]_<commit>\`; mọi trường hợp khác → `scratch\`. `tag` là phiên bản dữ liệu của bộ (dữ liệu vào + đáp án, khai báo trong `SUITES`), hiện là `core-r4` và `jis-r3`. Kết quả chính thức **không bao giờ bị ghi đè**.

## 2. Các bộ dữ liệu

**Bộ chính là `core`.** Mọi thay đổi trong `tools\src\` phải chạy `core`; `native` là bộ phụ để bắt hồi quy trên PDF chữ gốc đơn giản hơn.

| Bộ | Tài liệu | Thư mục đo |
| :-- | :-- | :-- |
| `core` | 24 trang khó, dịch **đầy đủ mọi chữ cần dịch**, cộng 6 trang đối chứng (xem bảng dưới) | `jis-acq\work_690842b` + `suite-core\{airtac,misumi,hiwin,mindman,nasa-r4,jhf,army08,army11}` |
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
| `nasa` | 23, 54, 79 | Scan có lớp OCR cũ | p23: chú thích ảnh chụp; p54: biểu đồ có nhãn trục xoay 90°, nhãn vùng trên nền chấm và dải gạch chéo, 3 nhãn chéo ~40°, lớp OCR cũ toàn rác; p79 (từ `r4`): nhãn chéo 75° sát đường cong, nhãn chéo hai dòng sát đường nét đứt, nhãn trục dọc hai dòng, đoạn văn hai cột. Từ `r4` nhãn dọc và nhãn chéo dịch bằng `span_ids` của vùng chữ prepare v0.6.0 tìm ra, nên bench kiểm tra được đường vẽ nhãn xoay |
| `army08`, `army11` | 08: 1, 29, 33; 11: 99, 344, 393 | Scan danh mục phụ tùng quân đội | **Trang đối chứng** (từ `r4`): không có nhãn dọc hay chéo, nên mọi vùng chữ xoay prepare tìm ra là dương tính giả (`rotated_spans` phải bằng 0). Bản dịch có sẵn cho 08 p1, p33 và 11 p344 |
| `jhf` | 9, 42 | Chữ gốc, nhãn CAD là đường cong vector | p42: ~18 nhãn CAD không có trong lớp chữ, phải lấy bằng `OcrRegion` rồi khai báo `box` |

Đặc điểm cần nhớ khi đọc số:
- Bản dịch `core` đã phủ hết chữ cần dịch, nên `untranslated_spans` chỉ còn logo, đơn vị (`inch`, `[inch]`) và chữ trên ảnh icon. Chỉ số này tăng là có lỗi thật.
- `manual_boxes` của `core` cao vì nhiều nhãn không có trong lớp chữ (JHF p42, ô gộp). Công cụ tự nhận ra được các nhãn này thì chỉ số giảm; đó là một hướng cải tiến đo được.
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
| prepare | `required` | số vùng trong đáp án | – | |
| prepare | `required_unspanned` | vùng đáp án mà các vùng chữ nằm trong nó (hoặc vùng chữ chứa nó, từ `r3`) **không đọc ra được** ≥70% số từ (chấp nhận lỗi OCR nhẹ, từ dính liền): prepare bỏ sót hoặc ra chữ rác. Ô bị gộp vẫn đọc được chữ nên đo bằng `rule_crossing_spans` | ↓ | 0 |
| render | `required_uncovered` | vùng đáp án bị các khung đã dịch phủ **dưới 50%**: chữ tiếng Anh còn nguyên trên ảnh | ↓ | 0 |
| prepare | `rotated_spans` | vùng chữ xoay hoặc chéo (`rot90`, `rbox`). Trên trang đối chứng phải bằng 0 | – | |
| prepare | `extra_spans` | vùng chữ có từ (≥3 chữ cái liền, không phải nhiễu) không chạm vùng đáp án nào: chỉ số **độ chính xác** gần đúng. Mã, logo, số hiệu cũng nằm ở đây nên chỉ để tham khảo; tăng vọt là prepare bắt đầu đọc thứ mới, cần xem | – | |
| render | `erase_residue` | mục còn **mực chữ Anh sau khi xóa** (≥25 px): khối mực màu chữ nằm trọn trong vùng chữ gốc của mục (với nhãn chéo: trong dòng chữ của từng vùng chữ gốc), trước đó cũng là mực. Đường kẻ, lưới chạy ra ngoài nhãn không tính. `erase_residue_px` là tổng số điểm ảnh, để tham khảo | ↓ | 0 |
| render | `erase_damage` | mục mà bước xóa **đổi điểm ảnh ngoài nét chữ gốc**: ≥4% khung (mảng tô phẳng trên nền chấm, hạt scan hay dải gạch; xóa mất nét bản vẽ), hoặc với nhãn chéo ≥500 px ngoài các dòng chữ (xóa nhầm nét đứt, đường cong) | ↓ | 0 |
| e2e | `remap_lost` | (chỉ `--e2e`) mục đóng băng không còn vùng chữ mới nào để gắn vào: bị bỏ, chữ Anh ở đó còn nguyên | ↓ | 0 |
| e2e | `remap_changed` | (chỉ `--e2e`) mục mà vùng chữ mới đọc ra khác chữ cũ (tỉ lệ < 0.8): prepare đã tách, gộp hoặc đọc lại chữ đó | ↓ | 0 |
| công sức | `manual_boxes` | mục dùng `box` không có `span_ids` (người dịch phải tự vẽ khung) | ↓ | 0 |
| công sức | `repeat_items` | mục sinh từ quy tắc `repeat` | – | |

Giới hạn đã biết của các chỉ số:
- `rule_crossing_spans` trên PDF chữ gốc (native) có báo nhầm, ví dụ chữ kích thước trên bản vẽ đè lên đường gióng; trên trang OCR thì gần như toàn là lỗi thật.
- `shrunk` và `cohort_spread` chỉ tính mục có `span_ids`. Đổi một mục từ `box` sang `span_ids` có thể làm chúng nhích lên dù trang đẹp hơn.
- Cảnh báo do chính công cụ phát ra: khi sửa ngưỡng cảnh báo thì chỉ số đổi mà chất lượng không đổi. Ghi rõ điều đó trong ghi chú khi gặp.
- `erase_residue` và `erase_damage` đo trên ảnh **sau bước xóa, trước khi vẽ chữ Việt**: renderer ghi thêm `rendered\page_XXXX_erased.png/.json` khi bench đặt biến môi trường `LUKA_BENCH_ERASED` (bản dịch thật không ghi). Mã cũ hơn chỉ số không ghi tệp này nên không có giá trị; `compare` bỏ qua chỉ số chỉ có ở một bên. Viền mờ và nét mảnh của chữ scan (mực nhạt hơn nối liền nét chữ, cách nét ≤6 px) tính là chữ khi đo `erase_damage`, vì xóa sạch chữ thì phải xóa cả chúng. Trên nhãn ngang, khối mực ngắn hơn 1/4 chiều cao dòng chữ là chấm nền (chấm lưới nằm trong khung chữ OCR), không tính vào `erase_residue`. Giới hạn: mực sót dính liền một đường kẻ chạy ra ngoài nhãn chỉ được đếm phần không thẳng hàng với đường kẻ; trên nhãn chéo, chữ dính vào đường cong không được đếm.
- `untranslated_spans` chỉ đếm vùng chữ **mà công cụ tìm thấy**; chữ bị bỏ sót hoàn toàn chỉ lộ ra ở `required_unspanned` và `required_uncovered`.
- Bản dịch đóng băng nên `required_uncovered` chỉ đổi khi công cụ áp bản dịch khác đi (vd `repeat` khớp được nhiều vùng hơn, hoặc prepare tìm thêm vùng chữ khớp một quy tắc `repeat`), hoặc khi công cụ làm rơi mục.
- `--e2e`: vùng chữ mà prepare mới tìm thêm thì không có bản dịch đóng băng, nên `untranslated_spans` tăng dù prepare tốt lên. Phần tốt lên đó xem ở `required_unspanned`. Một vùng chữ mới bị gộp qua hai mục chỉ được gắn vào mục có phần chồng lớn hơn (nếu đạt 50% diện tích), mục kia có thể thành `remap_lost`. Đó là tác động thật của việc gộp.
- **Thời gian** (`metrics.json` → `timing`, giây đồng hồ cho `prepare_s`, `render_s`, `build_pdf_s` theo từng tài liệu) có nhiễu. `compare` chỉ báo `SLOWER` khi chậm hơn 1,5 lần **và** hơn 5 giây, và chỉ khi hai lần chạy cùng một máy (`meta.json` → `machine`); `SLOWER` làm mã thoát khác 0. Kết quả cũ hơn mốc `core-r2_5f1400e` không có thời gian.
- `outside_changed_px` = 8 ở t08 trang 1 của bộ `multi` cũ (có từ trước 690842b): dấu thanh của dòng đầu mục `d` nhô lên trên khung khoảng 5px.

## 4. Kiểm tra đạt/không đạt (`dev\bench_expectations.json`)

Mỗi lỗi đã sửa thành một kiểm tra: `span_exists`, `no_span_regex`, `item_min_size` (chữ + điểm gần + cỡ tối thiểu; mục phải cách điểm tối đa 40px, cùng chữ ở chỗ khác không tính), `item_style` (như `item_min_size`, kèm các khóa tùy chọn `rotate` (độ, lệch tối đa 3), `size` [min, max], `bold`, `lines` = số dòng vẽ ra: giữ đúng dáng chữ gốc của nhãn xoay/chéo), `max_metric`. `page` là một trang (`jis/p4`), một mẫu (`*`, `jis/*`) hoặc danh sách mẫu; với mẫu, kiểm tra phải đúng trên mọi trang khớp. Trường `note` ghi lỗi gốc và commit sửa. `compare` đánh dấu **REGRESSED** khi một kiểm tra từng đạt nay hỏng.

Chế độ `run` (chỉ render) đọc vùng chữ đóng băng, nên bỏ qua `max_metric` theo chỉ số prepare (`required_unspanned`, `rule_crossing_spans`...); `--prepare` bỏ qua các kiểm tra render; `--e2e` chấm tất cả. Trường `modes` (vd `["e2e"]`) giới hạn một kiểm tra vào các chế độ đó, cho kiểm tra render chỉ đúng khi prepare mới tìm ra vùng chữ.

**Lỗi đang mở** ghi thành kiểm tra có `"xfail": true` (note bắt đầu bằng `MỞ:`). Chúng được báo `XFAIL` và không tính là hỏng. Khi một bản sửa làm kiểm tra đó đạt, `run`/`compare` báo **XPASS**: đó là bằng chứng đã sửa được lỗi. Sau đó bỏ cờ `xfail` để nó thành kiểm tra chặn hồi quy.

## 4b. Đáp án (`no-upload-dev\bench\required\`)

Mỗi trang của `core` có một danh sách **vùng bắt buộc phải dịch**: `{"box": [x1,y1,x2,y2], "text": "<chữ tiếng Anh đúng>", "src": "<nguồn>"}`, tọa độ pixel 250 DPI. Đáp án nằm ngoài thư mục đóng băng; `meta.json` lưu `required_hash`, và `compare` từ chối so hai lần chạy khác đáp án.

Cách lập (đã làm cho 24 trang, 1278 vùng; làm lại như vậy khi thêm trang):
1. `python dev\bench.py seed-required <thư mục>`: tạo bản nháp từ bản dịch đã kiểm tra. Mỗi mục thành một vùng, mỗi vùng khớp `repeat` thành một vùng; mục `box` thủ công để trống chữ (`todo`).
2. Điền chữ tiếng Anh **đúng** (không chép chữ OCR rác) cho mọi vùng `todo` và mọi vùng gieo từ chữ rác.
3. Rà các vùng chữ trong `page_XXXX_ai.txt` chưa được phủ và **xem ảnh trang** để thêm chữ bị sót hoàn toàn (nhãn không có trong lớp chữ, nhãn chéo, chữ trong icon). Không đưa vào: mã, ký hiệu, số, đơn vị, logo, chữ in trên thân sản phẩm.
4. Khung vùng đáp án ôm **đúng chữ cần dịch**, không phải cả vùng chữ chứa nó. Ví dụ `Thru.hole` trong `M4x0.7 Thru.hole:Φ3.4` chỉ lấy khung của `Thru.hole`, nếu không bản dịch đúng vẫn bị tính là phủ dưới 50%. Đã sửa 36 vùng như vậy ở `r3`, kiểm bằng ảnh vẽ khung lên trang gốc.
5. Sửa đáp án là đổi dữ liệu: tăng `tag` của bộ và chạy lại mốc cho cả mã cũ lẫn mã mới.

## 5. Quy trình bắt buộc khi sửa `tools\src\`

1. **Trước khi sửa:** ghi giả thuyết, chỉ số mục tiêu (phải tốt lên) và chỉ số bảo vệ (không được xấu đi). Nếu là lỗi cụ thể, thêm kiểm tra vào `bench_expectations.json` trước (nó phải hỏng trên mã cũ).
2. **Mốc:** dùng kết quả chính thức của commit HEAD. Nếu chưa có thì tạo: `python dev\bench.py run --suite <bộ>` (cây sạch) hoặc `python dev\bench.py run --suite <bộ> --rev HEAD` (khi đang có thay đổi chưa commit; mã HEAD chạy trong worktree tạm). Không so với một dòng cũ trong bảng.
3. **Ứng viên:** sửa mã, chạy `python dev\bench.py run --suite <bộ>` (cây bẩn, nên tự vào `scratch\<bộ>_<commit>-dirty`; thêm `--force` để chạy lại).
4. **So:** `python dev\bench.py compare no-upload-dev\bench\results\<bộ>_<HEAD> no-upload-dev\bench\scratch\<bộ>_<HEAD>-dirty`. Lệnh từ chối so nếu dữ liệu vào khác nhau. Báo cáo `report.md` nằm trong `scratch\compare_...\`.
5. **Xem bằng mắt toàn bộ** `scratch\compare_...\regions\*.png` (trên = trước, dưới = sau) và điền nhận xét cho từng trang ở cuối `report.md`.
6. **Chỉ chấp nhận khi:** chỉ số mục tiêu tốt lên vượt ngưỡng, không chỉ số nào `WORSE` (hoặc có lý do ghi trong nhận xét), không kiểm tra nào REGRESSED, `outside_changed_px` không tăng, và mọi vùng ảnh thay đổi đã xem là tốt hơn hoặc trung tính. Mã thoát của `compare` khác 0 khi có `WORSE` hoặc REGRESSED.
7. **Sau khi commit:** chạy `python dev\bench.py run --suite <bộ>` để tạo kết quả chính thức cho commit mới, sao sang `dev\benchmarks\<bộ>_<commit>.json` (gồm `meta` + metrics), thêm một dòng vào bảng mục 7 kèm tóm tắt `compare`.
8. Sửa prepare (`ocr_parser`, `prepare_engine`, `layout_barriers`...): thêm cho cả hai phiên bản
   - `run --prepare`: prepare lại từ PDF gốc, chỉ đo tầng prepare. So hai kết quả `_prep`.
   - `run --e2e`: prepare lại, **ánh xạ bản dịch đóng băng sang vùng chữ mới** rồi dựng ảnh, để thấy tác động tới trang cuối. So hai kết quả `_e2e`, và xem ảnh ghép như bước 5.

   Phép ánh xạ: vùng chữ mới trùng hệt vùng cũ (khung + chữ) giữ đúng mục cũ, hoặc vẫn để trống nếu người dịch đã bỏ qua nó. Vùng chữ khác đi thì gắn vào mục có các vùng cũ chứa ≥50% diện tích của nó, giữ thứ tự đọc cũ. Prepare không đổi thì bản dịch ánh xạ ra y hệt (đã kiểm trên cả 23 trang). `remap_lost` và `remap_changed` cho biết bao nhiêu mục bị ảnh hưởng.

## 6. Đổi dữ liệu vào (đổi mốc)

Khi buộc phải đổi dữ liệu vào (prepare mới làm đổi ID vùng chữ, sửa bản dịch, thêm tài liệu):
- Tạo thư mục dữ liệu mới, **không sửa thư mục cũ** (ví dụ `jis-acq\work_690842b`), rồi cập nhật `SUITES` trong `dev\bench.py`.
- Chạy **cả mã cũ** (`--rev <commit trước>`) lẫn mã mới trên dữ liệu mới để có cặp so sánh cùng dữ liệu. Ghi vào bảng là "đổi mốc", không nối tiếp các dòng trước.
- Mỗi kết quả lưu `input_hash` và `required_hash` theo từng thư mục; hai kết quả khác một trong hai mã băm thì không được đặt cạnh nhau như so sánh tiến bộ.
- Tăng `tag` của bộ trong `SUITES` (`r2` → `r3`) để tên kết quả mới không trùng kết quả cũ.

## 7. Kết quả chính thức (bộ đo `dev\bench.py`)

### 7.0b Mốc hiện hành: `core-r4` (nhãn xoay dịch bằng `span_ids`, trang đối chứng, chỉ số xóa)

Từ đây so mọi thay đổi với `core-r4_<HEAD>`. Dữ liệu `r4` (2026-12-04):
- NASA prepare lại bằng v0.6.0 thành `suite-core
asa-r4`, thêm p79. Bản dịch đóng băng p23/p54 được ánh xạ sang vùng chữ mới (`remap_lost` 0). Nhãn dọc p54 chuyển từ khung thủ công sang `span_ids`, thêm mục cho 3 nhãn chéo. p79 dịch mới: nhãn chéo 75°, nhãn chéo hai dòng, nhãn trục dọc hai dòng, đoạn văn hai cột. Đáp án p79: 43 vùng. `core` có 1278 vùng đáp án.
- 6 trang scan quân đội (`army08`, `army11`) làm trang đối chứng: `rotated_spans` phải bằng 0.

| Kết quả | shrunk | OVERFLOW | TINY | outside_px | untranslated | required_unspanned | required_uncovered | erase_residue | erase_damage | Kiểm tra | Lỗi mở (xfail) |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | :-: | :-: |
| `core-r4_2f4faf8` (v0.6.0, render) | 8 | 0 | 5 | 396 | 31 | 29¹ | 12 | — | — | 16/24² | 3 còn hỏng |
| `core-r4_2f4faf8_prep` | — | — | — | — | — | 6 | — | — | — | 10/10 | 4 còn hỏng |
| `core-r4_2f4faf8_e2e` | 8 | 0 | 5 | 396 | 31 | 6 | 11 | — | — | 21/29² | 7 còn hỏng |
| `core-r4_46d18b6` (render) | 8 | 0 | 5 | 396 | 31 | 29¹ | 12 | 11 | 20 | 26/26 | 5 còn hỏng |
| `core-r4_46d18b6_prep` | — | — | — | — | — | 6 | — | — | — | 10/10 | 4 còn hỏng |
| `core-r4_46d18b6_e2e` | 8 | 0 | 5 | 396 | 31 | 6 | 11 | 9 | 20 | 32/32 | 9 còn hỏng |
| `core-r4_5367e8c` (render; bộ đo mới³) | 8 | 0 | 5 | 396 | 31 | 29¹ | 12 | 12 | 1 | 26/26 | 5 còn hỏng |
| `core-r4_5367e8c_prep` | — | — | — | — | — | 6 | — | — | — | 10/10 | 4 còn hỏng |
| `core-r4_5367e8c_e2e` | 8 | 0 | 5 | 396 | 31 | 6 | 11 | 10 | 1 | 32/32 | 9 còn hỏng |
| `core-r4_c892455` (render) | 8 | 0 | 5 | 396 | 31 | 29¹ | 12 | 10 | 1 | 26/26 | 5 còn hỏng |
| `core-r4_c892455_prep` | — | — | — | — | — | 6 | — | — | — | 10/10 | 4 còn hỏng |
| `core-r4_c892455_e2e` | 8 | 0 | 5 | 396 | 31 | 6 | 11 | 8 | 1 | 32/32 | 9 còn hỏng |
| `core-r4_e4b132d` (render; bộ đo mới⁴) | 8 | 0 | 5 | 396 | 31 | 29¹ | 12 | 11 | 0 | 26/26 | 4 còn hỏng |
| `core-r4_e4b132d_prep` | — | — | — | — | — | 6 | — | — | — | 10/10 | 4 còn hỏng |
| `core-r4_e4b132d_e2e` | 8 | 0 | 5 | 396 | 31 | 6 | 11 | 9 | 0 | 32/32 | 8 còn hỏng |
| `core-r4_10f4638` (render) | 8 | 0 | 5 | 396 | 31 | 29¹ | 12 | 12 | 0 | 26/26 | 4 còn hỏng |
| `core-r4_10f4638_prep` | — | — | — | — | — | 6 | — | — | — | 10/10 | 4 còn hỏng |
| `core-r4_10f4638_e2e` | 8 | 0 | 5 | 400 | 31 | 6 | 11 | 9 | 0 | 32/32 | 8 còn hỏng |

¹ Như `r3`: chế độ `run` đọc vùng chữ đóng băng.
³ Từ 5367e8c, `erase_damage` tính viền mờ của chữ scan là chữ, và `erase_residue` bỏ chấm nền nhỏ hơn 1/4 dòng chữ. Đo lại mã 022b3a8 (engine như 46d18b6) bằng bộ đo mới: `erase_damage` 20 → 3 (còn NASA p54 N7, N11 tô phẳng trên nền chấm và Misumi p2), `erase_residue` 11. Phần chênh với cột 46d18b6 là báo nhầm của bộ đo cũ, chủ yếu viền chữ mờ ở NASA p23/p54 và bảng JIS.
⁴ Từ e4b132d, `erase_damage` tính mẩu dài ra nằm trong vùng chữ là nét chữ (chữ ~13 px nét mảnh vỡ thành mẩu ≤16 px), và viền mờ chỉ lấy điểm ảnh nhạt. Đo lại engine c892455 (mã a4f2f50) bằng bộ đo mới: `erase_damage` 1 → 0 (Misumi p2 A44 `Position of Highest Sensitivity`: đã xem, đường gióng còn nguyên, cờ cũ là báo nhầm); bộ `native` 9 mục báo nhầm ở Omron p6 → 0.
² Mã v0.6.0 không ghi `bold`/`lines` vào `layout.json`, nên 8 kiểm tra `item_style` hỏng ở trường đó (góc và cỡ đều đạt), và không có ảnh sau bước xóa nên không có `erase_*`.

Ba tiêu chí mới và điều chúng tìm ra (`2f4faf8 → 46d18b6`):
- **Mực sót và hư hại khi xóa** (`erase_residue`, `erase_damage`, đo trên ảnh sau bước xóa, trước khi vẽ chữ Việt). Đã kiểm bằng mắt từng mục bị báo:
  - JIS p5: mảnh `F+` còn lại sau khi xóa `AF+Adjustable Stroke` trên bản vẽ (lỗi mở).
  - NASA p54: 13 mục tô mảng xám phẳng lên nền chấm và dải gạch chéo (`VÙNG HƯ HẠI BỀ MẶT…`, `VÙNG TUỔI THỌ TĂNG CAO`, `TỐC ĐỘ MÒN`), dải chú thích trên giấy scan sáng hơn nền. NASA p23: 3 chú thích. Đây là lỗi mở cũ, nay có số đo.
  - JIS p6, p10 ở chế độ `run`: nửa vòng số khoanh tròn còn sót, vì vùng chữ đóng băng chép số khoanh vào nhãn. Ở `--e2e` (số khoanh giữ nguyên ảnh) bằng 0, nên kiểm tra cứng chỉ chấm ở `--e2e`.
  - **Lỗi thật của v0.6.0, đã sửa trong 46d18b6:** NASA p79, xóa nhãn chéo hai dòng `COMPARABLE LIFE / FOR ROTATING BEARINGS` xóa luôn một đoạn dài nét đứt của đường cong chạy sát nhãn (nét gạch có cỡ như ký tự). Nay nét dẹt (dài theo hướng nhãn, mỏng theo chiều ngang nhãn so với chiều cao chữ) được giữ. Chỉ số nhãn chéo của `erase_damage` báo 1 trên ảnh xóa của mã cũ và 0 trên mã mới. Còn lại: nét đứt nay chạm phần trên chữ `TƯƠNG ĐƯƠNG` của bản dịch; một mảnh gạch dính đầu lưới ở đầu dưới nhãn vẫn bị xóa.
  - Đã thử và bỏ khi hiệu chỉnh: so độ lệch chuẩn của chỗ tô với giấy quanh đó, so hạt cao tần, so tông màu ở mép vùng xóa. Cả ba báo nhầm hàng loạt trên bảng JIS/AirTAC chữ gốc (dòng nền xám xen trắng, đường kẻ bảng).
- **Kiểu chữ của nhãn xoay** (`item_style`): 3 nhãn chéo p54, nhãn chéo 75° và nhãn chéo hai dòng p79 (góc, cỡ 36–50, không đậm, số dòng), nhãn dọc hai/ba dòng p54, nhãn trục dọc hai dòng p79.
- **Độ chính xác của prepare:** `rotated_spans` = 0 trên cả 6 trang đối chứng ở `_prep` và `_e2e`. `extra_spans` (tham khảo) 330.

So sánh `2f4faf8 → 46d18b6`: render và `_e2e` chỉ đổi ảnh NASA p79 (nét đứt được giữ, đã xem), `_prep` không đổi; 0 chỉ số xấu đi, 0 kiểm tra hồi quy, 0 `SLOWER`. Lượt ứng viên đầu báo `SLOWER` (prepare JIS 103 → 178 giây) do máy bận: đo riêng prepare AirTAC 12,5 giây cả hai mã, render JIS 32,9 (v0.6.0) / 34,7 (mới) / 36,3 giây (mới, chế độ bench ghi thêm ảnh sau bước xóa).

`outside_changed_px` 396 (r3: 114) chủ yếu từ NASA p79 (274 px): dấu thanh dòng đầu của đoạn văn nhô trên khung và đầu dưới của nhãn chéo vẽ ra ngoài khung thẳng trục của nó, giống trường hợp t08 trong mục 3.

Xóa chữ theo nét trên nền scan (`46d18b6 → 5367e8c`): chỉ NASA p54 đổi ảnh ở cả render và `_e2e`, `_prep` không đổi, 0 kiểm tra hồi quy, 0 `SLOWER`. 15/19 nhãn p54 dùng cách xóa mới; JIS, AirTAC, trang quân đội và NASA p23 (giấy trắng 254) giữ cách tô cũ (kiểm từng điểm ảnh: 0 khác biệt ngoài p54). Đã xem bằng mắt ảnh sau bước xóa và trang dịch:
- **Tốt lên:** không còn mảng xám/trắng phẳng. Lưới chấm, cột caro, trục và đường cong đi qua nhãn N11/N12 được giữ; hạt giấy liền qua chỗ xóa ở các chú thích; ký hiệu nhỏ `(mm)` và dấu phẩy cũng được xóa.
- **Còn lại:** N7 `REGION OF INCREASED LIFE` để lại vệt nhạt hình chữ vì chấm mịn quanh chữ được vá bằng nền sáng hơn. N11 còn một mảnh chữ `L` dính liền cột caro, và phần cột caro sát chữ bị khuyết. `erase_residue` p54 tăng 1 → 2: thêm đoạn đường viền dọc trong khung N7. Giữ lại là đúng (cách tô cũ xóa mất nó), nhưng chỉ số vẫn đếm.
- **Đã thử và bỏ:** mở hình thái 1 px để tách chữ khỏi lưới mịn (làm vỡ nét chữ mảnh, mực sót tăng); lấy mẫu nền ngẫu nhiên khi không tìm được mảng sạch (vẽ lại hình chữ bằng tông lưới xám).

Xóa nhãn trên bản vẽ theo từng chữ (`5367e8c → c892455`): 6 trang đổi ảnh ở render và `_e2e` (JIS p5, p13, p14, AirTAC p9, Misumi p2 và NASA p54 vài điểm ảnh), `_prep` không đổi, 0 chỉ số xấu đi, 0 kiểm tra hồi quy, 0 `SLOWER`. `erase_residue` 12 → 10 (JIS p5 5 → 3). Đã xem từng vùng đổi: đường gióng dọc qua `Adjustable Stroke` (p5), đường dẫn chéo của `Thru.hole` (p13) và đường dẫn ở AirTAC p9 nay liền mạch, chữ vẫn sạch. Misumi p2 và NASA p54 không thấy khác biệt.
- **Lượt ứng viên giữa chừng (5dbca57) bị chặn nhờ bench:** kiểm tra cứng `erase_residue` hỏng ở JHF p42 (mực sót 22 412 px). Tiêu đề chữ trắng trên dải xanh bị xóa như chữ tối, để lại các khối quanh chữ. Sửa trong c892455: chữ sáng trên nền tối giữ cách tô cũ, kèm test.
- **Còn lại:** JIS p5 `AF+Adjustable Stroke` còn chóp trên chữ `S` dính đầu đường gióng; mẩu chữ `r` sát đường gióng ở C2.

Nhãn có leader lọt vào khung xóa theo từng chữ (`c892455 → e4b132d`, v0.6.2): 7 trang đổi ảnh ở render và `_e2e`, `_prep` không đổi, 0 kiểm tra hồi quy, 0 `SLOWER`. Bộ `native` (so với `native_dd6b5f1`): 9 trang đổi ảnh, 0 chỉ số xấu đi, 3/3 kiểm tra (thêm `erase_damage` = 0). Đã xem từng vùng đổi:
- **Tốt lên:** Omron G5 p6, 10 leader quanh hình servo nay đủ dài tới chữ (trước bị cụt một đoạn ở đầu), chữ nhỏ 13 px xóa sạch, không còn số "3" hay cả nhãn `External encoder connector (CN4)` sót lại. JIS p5 giữ mũi tên đường kích thước dưới `AF+Adjustable Stroke` và đầu leader `Không nam châm`. JIS p13/p14 giữ cả vạch ngang lẫn leader chéo của `4-ΦN Thru.hole`. Misumi p2 giữ đầu leader `Cylinder` và khung viền nhãn `Table 1`, dấu ngoặc cao quanh `(Nitrile Rubber)` được xóa.
- `erase_residue` JIS p5 3 → 4: đoạn đường gióng dọc nằm trong vùng chữ C1/C2 nay được giữ (cách cũ xóa mất). Giữ là đúng, chỉ số vẫn đếm (như NASA p54 N7).
- **Ứng viên bị loại nhờ xem bằng mắt:**
  - Lượt đầu chuyển cả đoạn văn sang xóa từng chữ. JIS p10, p11 còn sót dấu chấm, chữ `A`, `ACO` lẫn trong chữ Việt.
  - Lượt hai xóa mọi nét nằm trọn trong khung. Nó cắt leader chéo `Thru.hole` vì leader mảnh 1 px bị tách thành từng bậc 4-liên thông; sửa bằng nhóm 8-liên thông và bỏ qua nhóm chạm đường kẻ.
  - Lượt ở 1916b7b làm render NASA chậm 10 → 15 giây: hai đoạn văn scan lớn ở p79 đi đường xóa từng chữ (1,5 giây mỗi đoạn) mà vẫn sót chữ `d` ở mép khung. e4b132d giữ cách tô phẳng cho đoạn văn.
- **Còn lại:** JIS p11 hình bàn tay cạnh đoạn văn vẫn mất phần cổ tay như v0.6.1 (đoạn văn giữ cách tô phẳng). JIS p8 chữ `n` cuối dòng nằm ngoài vùng chữ OCR và lấn quá mép khung nên vẫn sót.

Nhãn `box` thủ công xóa như nhãn có vùng chữ, cắt ký tự rác của lớp OCR cũ (`e4b132d → 10f4638`, v0.6.3): 5 trang đổi ảnh ở render, 6 ở `_e2e` (thêm AirTAC p3), `_prep` không đổi, 0 kiểm tra hồi quy, 0 `SLOWER`. Bộ `native` không đổi (0 trang đổi ảnh, 3/3). Đã xem từng vùng đổi:
- **Tốt lên:** NASA p54, 4 nhãn chữ dọc khoanh `box` (`% MÀNG DẦU`, `TỐC ĐỘ MÒN (g/1000 vòng)`, hai nhãn `VÙNG…`) không còn mảng xám phẳng: nền chấm, dải gạch chéo và dải xám giữ nguyên, chữ đen thay vì xám. `TỐC ĐỘ MÒN` 22 → 44 px (khung dẹt giữ một dòng). `VÙNG TUỔI THỌ TĂNG CAO` (`_e2e`, prepare mới) vẽ đúng trên dải trắng thay vì lấn trái lên nền chấm, vì vùng chữ không còn ký tự rác `'"''`. JHF p42 (11 vùng), JHF p9: leader và đường kích thước chạy tới nhãn khoanh `box` nay liền mạch. AirTAC p3: tiêu đề bảng `Cỡ nòng (mm)` lấy đúng màu chữ gốc `#302C28` thay vì đen.
- `erase_residue` Misumi p2 2 → 3: bộ đo nay chấm cả nhãn `box` có vùng chữ bên trong. Mục mới (A36 `Nominal Thread Dia.`) là đường kẻ dọc của ô bảng nằm trong khung người dịch vẽ; nét chữ đã sạch, giữ đường kẻ là đúng. Nhãn `box` không chứa vùng chữ nào không được chấm (không biết đâu là chữ).
- **Ứng viên bị loại nhờ xem bằng mắt:** thử xóa từng chữ cả nhãn `box` không có vùng chữ trên giấy trắng (JIS p7 `Washer`): mọi nét nằm trọn trong khung đều bị coi là chữ, mất cả gạch chân lẫn đầu leader. Giữ cách tô phẳng cho trường hợp này.
- **Còn lại:** NASA p54 `TỐC ĐỘ MÒN` vẫn hơi xám và nằm trên nền chấm thay vì dải trắng của nhãn gốc (người dịch khoanh `box` vì vùng chữ `o w. : WEAR RATE` có rác chứa chữ cái, prepare không dám cắt).

### 7.0a Mốc `core-r3` (đáp án siết khung nhãn nằm trong vùng chữ)

Mốc trước `core-r4`. Engine của c1a82bc giống hệt 690842b.

| Kết quả | shrunk | OVERFLOW | TINY | outside_px | untranslated | required_unspanned | required_uncovered | Kiểm tra | Lỗi mở (xfail) |
| :-- | --: | --: | --: | --: | --: | --: | --: | :-: | :-: |
| `core-r3_dd6b5f1` (v0.3.0) | 12 | 1 | 15 | 131 | 43 | 37 | 57 | 9/12 | 12 còn hỏng |
| `core-r3_c1a82bc` | 8 | 0 | 5 | 114 | 43 | 37 | 55 | 12/12 | 12 còn hỏng |
| ứng viên: nhãn nằm trong vùng chữ (`scratch\core-r3_c1a82bc-dirty`) | 8 | 0 | 5 | 114 | 31 | 37 | **17** | 16/16 | 12 còn hỏng |
| `core-r3_1ac4f9d` (v0.4.0) | 8 | 0 | 5 | 114 | 31 | 37 | 17 | 16/16 | 12 còn hỏng |
| `core-r3_d53fbf4_e2e` (mốc cho sửa prepare) | 8 | 0 | 5 | 114 | 31 | 37 | 17 | 16/16 | 12 còn hỏng |
| ứng viên: nhãn chữ dọc trên scan (`scratch\core-r3_d53fbf4-dirty_e2e`) | 8 | 0 | 5 | 114 | 31 | **30** | 17 | 16/16 | 12 còn hỏng |
| `core-r3_0932a8d` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 17 | 15/15 | 5 còn hỏng |
| `core-r3_0932a8d_prep` | — | — | — | — | — | 30 | — | 8/8 | 7 còn hỏng |
| `core-r3_0932a8d_e2e` | 8 | 0 | 5 | 114 | 31 | 30 | 17 | 17/17 | 12 còn hỏng |
| `core-r3_18a54da` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 17 | 15/15 | 5 còn hỏng |
| `core-r3_18a54da_prep` | — | — | — | — | — | **14** | — | 9/9 | 7 còn hỏng |
| `core-r3_18a54da_e2e` | 8 | 0 | 5 | 114 | 31 | **14** | 17 | 18/18 | 12 còn hỏng |
| `core-r3_9fa4985` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 17 | 15/15 | 5 còn hỏng |
| `core-r3_9fa4985_prep` | — | — | — | — | — | **12** | — | 9/9 | 7 còn hỏng |
| `core-r3_9fa4985_e2e` | 8 | 0 | 5 | 114 | 31 | **12** | 17 | 18/18 | 12 còn hỏng |
| `core-r3_b797d55` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | **15** | 15/15 | 5 còn hỏng |
| `core-r3_b797d55_e2e` | 8 | 0 | 5 | 114 | 31 | 12 | **15** | 18/18 | 12 còn hỏng |
| `core-r3_e5aee72` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 15 | 15/15 | 4 còn hỏng |
| `core-r3_e5aee72_prep` | — | — | — | — | — | **10** | — | 9/9 | 6 còn hỏng |
| `core-r3_e5aee72_e2e` | 8 | 0 | 5 | 114 | 31 | **10** | **14** | 18/18 | 10 còn hỏng |
| `core-r3_aecc904` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 15 | 15/15 | 4 còn hỏng |
| `core-r3_aecc904_prep` | — | — | — | — | — | **9** | — | 9/9 | 5 còn hỏng |
| `core-r3_aecc904_e2e` | 8 | 0 | 5 | 114 | 31 | **9** | 14 | 19/19 | 9 còn hỏng |
| `core-r3_45d41e0` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 15 | 15/15 | 4 còn hỏng |
| `core-r3_45d41e0_prep` | — | — | — | — | — | 9 | — | 9/9 | 5 còn hỏng |
| `core-r3_45d41e0_e2e` | 8 | 0 | 5 | 114 | 31 | 9 | 14 | 19/19 | 9 còn hỏng |
| `core-r3_c56ac80_prep` | — | — | — | — | — | 9 | — | 9/9 | 5 còn hỏng |
| `core-r3_c56ac80_e2e` | 8 | 0 | 5 | 114 | 31 | 9 | 14 | 19/19 | 9 còn hỏng |
| `core-r3_b8ebc29` (render) | 8 | 0 | 5 | 114 | 31 | 37¹ | 15 | 15/15 | 4 còn hỏng |
| `core-r3_b8ebc29_prep` | — | — | — | — | — | **6** | — | 9/9 | 4 còn hỏng |
| `core-r3_b8ebc29_e2e` | 8 | 0 | 5 | 114 | 31 | **6** | 14 | 19/19 | 8 còn hỏng |

¹ Chế độ `run` đọc vùng chữ đóng băng nên `required_unspanned` ở đó là của dữ liệu vào, không phải của engine. Từ 0932a8d, `run` không chấm các kiểm tra `max_metric` theo chỉ số prepare nữa (chúng do `--prepare`/`--e2e` chấm), nên số kiểm tra của chế độ render giảm từ 16 xuống 15. `core-r3_1ac4f9d → core-r3_0932a8d`: 0 trang đổi ảnh, 0 chỉ số xấu đi, 0 kiểm tra hồi quy.

Chữ CAD nét vector và chữ trong hình trên trang chữ gốc (`0932a8d → 18a54da`, cả `_prep` lẫn `_e2e`):
- `required_unspanned` 30 → 14: JHF p42 18 → 2 (còn `(2 X STROKE A + STROKE B + Ba*)` thiếu dấu `+` và `R HOLES` thiếu `HOLES`). Thêm kiểm tra cứng `jhf/p42` tối đa 2. 0 kiểm tra hồi quy, 0 chỉ số xấu đi.
- `e2e` và render: 0 trang đổi ảnh. Bản dịch đóng băng của p42 dùng khung thủ công nên chưa dùng vùng chữ mới. Dịch thử p42 qua exe bằng `span_ids` của vùng mới (Render 0 cảnh báo, BuildPdf ra chữ tiếng Việt tìm kiếm được): chữ CAD cũ được xóa sạch, nét bản vẽ còn nguyên.
- Vùng chữ thêm ở trang khác của `core`: chỉ logo `HIWIN` (hiwin p15) và `SHOWN)` (jhf p9, một mảnh nhãn CAD thật). Misumi p2 không đổi: chữ trong icon vẫn không đọc được.
- Thời gian prepare tăng khoảng 1–2,5 giây mỗi trang chữ gốc trong lần chạy một hai trang (misumi 1,5 → 5,6; jhf 2 trang 2,2 → 7,1), dưới ngưỡng `SLOWER`. JIS dao động 95–126 giây giữa các lần chạy, không liên quan bản sửa (trang OCR không qua bước mới). Trên 20 trang JHF p30–49: 9 → 23 giây, tìm nhãn CAD thật ở 7 trang.
- Ngoài bộ đo: 18 trang `native` chỉ thêm logo (`FESTO`, `BUCHER`, `hydraulics`), nhãn biểu đồ thật (`at 140 bar`, `[bar]`) và 1 vùng rác (`nin: ton`).

Đọc lại quanh nhãn CAD ở 2x (`18a54da → 9fa4985`): `required_unspanned` 14 → 12 (JHF p42 2 → 1, JHF p9 1 → 0; còn `Ba*` bị OCR thành `Box`). JHF p9 vào danh sách kiểm tra cứng, JHF p42 siết còn tối đa 1. 0 trang đổi ảnh, 0 chỉ số xấu đi, 0 kiểm tra hồi quy. Prepare JHF 2 trang 7,1 → 7,8–9,4 giây; 21 trang JHF chậm thêm khoảng 2 giây. Trên 21 trang JHF chỉ thêm mảnh thật (`HOLE DIA.`, `(4) THREADED`, `Bx + (3 X STROKE)`); 12 trang `native` không thêm vùng rác mới (`UCHER` thành `BUCHER`).

Quy tắc lặp chịu 1 ký tự OCR nhầm (`9fa4985 → b797d55`, render và `_e2e`): `required_uncovered` 17 → 15. JIS p7 `AB+8troke` nhận quy tắc `AB+Stroke`; JIS p12 `AtStroke` nhận `A+ Stroke` (dịch `A+ Hành trình`). 2 trang đổi ảnh, cả hai đúng; JIS p12 vào danh sách kiểm tra cứng. Bộ `native` (so với `native_d53fbf4`) không đổi điểm ảnh nào, bộ `jis` 10/10.

Lượt OCR thứ hai trên trang scan (`b797d55 → e5aee72`): `required_unspanned` 12 → 10 (AirTAC p9 `C+Stroke`, JIS p13 `Aluminum alloy`), `required_uncovered` ở `_e2e` 15 → 14 (`C+Stroke` nhận quy tắc lặp có sẵn, dịch thành `C+Hành trình`). 2 lỗi mở đã sửa (XPASS), chuyển thành kiểm tra cứng; kiểm tra phủ của AirTAC p9 chỉ chấm ở `--e2e` (trường `modes` mới) vì bản dịch đóng băng không có vùng chữ này. Render 0 trang đổi ảnh; `_e2e` chỉ đổi AirTAC p9. Prepare JIS 99–124 giây (dao động giữa các lần chạy như trước), AirTAC 12 → 14, NASA 12 → 16 giây. Ngoài bộ đo: 0 vùng thừa trên 5 trang danh mục phụ tùng scan (t08, t11); NASA p56/p59 đọc thêm chú thích biểu đồ thật; NSK p29 (chữ trên nền ảnh) đọc thêm câu thật mà lượt đầu chỉ ra mảnh rác.

Tách dòng chữ gốc tại đường kẻ bảng nhìn thấy được (`e5aee72 → aecc904`): `required_unspanned` 10 → 9 (AirTAC p3 `size(mm) size(mm)`, lỗi mở cuối của AirTAC), `rule_crossing_spans` 200 → 198 (AirTAC p3, Misumi p2). AirTAC p3 vào danh sách kiểm tra cứng. 0 trang đổi ảnh ở cả render lẫn `_e2e` (bản dịch đóng băng của các ô này dùng khung thủ công), 0 kiểm tra hồi quy, prepare không chậm thêm (lần thử đầu đọc ký tự cho từng dòng làm JHF 7,6 → 14,5 giây; đọc một lần mỗi trang đã gỡ). Ngoài bộ đo: 0 dòng bị tách trên 18 trang `native` và 22 trang JHF, nơi bảng có đường phân cách vô hình.

Nhãn chéo trên biểu đồ scan (`c56ac80 → b8ebc29`, render so với `45d41e0`):
- `required_unspanned` 9 → 6: NASA p54 3 → 0, sửa lỗi mở cuối của prepare trên trang này. Kiểm tra `nasa/p54` tối đa 0 thành kiểm tra cứng. Kiểm tra phủ (`required_uncovered`) của p54 vẫn là lỗi mở về dữ liệu, vì bản dịch đóng băng chưa có mục cho 3 nhãn chéo.
- **Ảnh và chỉ số:** 0 trang đổi ảnh ở cả ba chế độ, 0 chỉ số xấu đi, 0 kiểm tra hồi quy. Không trang nào khác của `core` có vùng chữ chéo. Vùng chữ NASA p54 66 → 61 vì rác của lớp OCR cũ dưới nhãn chéo đã bị thay.
- **Thời gian prepare:** JIS 88,7 → 74,6 giây (dao động giữa các lần chạy), NASA 13,5 → 13,7.
- **Dịch thử bằng `span_ids`, xem trên ảnh trang:**
  - NASA p54: 3 nhãn nghiêng 40°, cùng cỡ 46, chữ thường. Đường cong và lưới giữ nguyên, chỗ xóa tô bằng hạt giấy scan.
  - NASA p79: `OSCILLATING BEARING LIFE` nghiêng 75° sát đường cong; nhãn hai dòng `COMPARABLE LIFE / FOR ROTATING BEARINGS` gộp thành một mục, vẽ hai dòng trong một dải. Cả ba nhãn cỡ 43.
- **Sửa trong lúc soi ảnh:**
  - Nhãn chéo bị nhận nhầm là chữ đậm: nét đo ở góc nghiêng dày hơn ~0,4 px so với cùng kiểu chữ dựng thẳng, nên trừ đi phần chênh đó.
  - Cỡ chữ bị đo phồng (62 thay vì 43) khi đường cong chạy dọc nhãn, hoặc khi nét gạch của đường đứt nằm cuối dòng: các nét này được xóa trước khi đo.
  - Chỗ xóa tô một màu phẳng lộ thành vệt sáng trên giấy scan: nay tô bằng điểm ảnh giấy lấy mẫu quanh đó.
  - Chữ dính đường lưới không đọc được: đường lưới ngang/dọc được xóa trên trang trước khi xoay thẳng nhãn, giữ nét chữ cắt ngang qua đường.
- **Ngoài bộ đo:** 0 nhãn chéo giả trên 10 trang của 2 tài liệu scan quân đội (`08`, `11`) và 9 trang NASA khác. Mỗi trang scan tốn thêm 0,2–1,5 giây.

Prepare chạy OCR song song với việc dựng trang (`45d41e0 → c56ac80`, `_prep` và `_e2e`):
- **Kết quả:** 0 trang đổi ảnh, 0 chỉ số thay đổi, 0 kiểm tra hồi quy. Đầu ra trên 14 trang JIS giống hệt từng byte so với mã cũ (chỉ khác đường dẫn ảnh preview).
- **Thời gian prepare:**
  - JIS: 104 → 88,7 giây (`_e2e` 96,6 → 84,0);
  - AirTAC: 13,5 → 10,9;
  - NASA: 14,7 → 13,5;
  - tài liệu chữ gốc nhỏ không đổi.
- **Đo trên JIS trước khi sửa:** dựng trang 11,7 giây, nhóm OCR 83,6, đo kiểu chữ 6,2, lượt thứ hai 8,7.
- **Đã thử nhưng bỏ:**
  - Tăng số tiến trình từ 4 lên 6 hoặc 8: thời gian nằm trong dao động giữa các lần chạy.
  - Lọc ứng viên chữ dọc: ứng viên giả là chi tiết bản vẽ CAD, lọc dễ làm sót nhãn thật.

Ký hiệu đường kính và số khoanh tròn trên trang scan (`aecc904 → 45d41e0`):
- OCR đọc `Ø` thành `®`/`©`; prepare đổi lại ở 67 vùng chữ JIS và 3 vùng AirTAC p9 (`Thru.hole:®5.2` → `Thru.hole:Ø5.2`, `©32~0100` → `Ø32~Ø100`). Số khoanh tròn dính đầu nhãn (`①Model` đọc thành `®Model`) được cắt thành vùng chữ mã `keep_ink`: 25/26 nhãn JIS. Nhãn thứ 26 là `® Magnet` ở p8, nơi khung OCR chỉ bắt được nửa vòng, nên giữ như cũ. Vị trí cắt đã kiểm trên ảnh trang. Bản đầu cắt sau hai glyph khi OCR trả về `@®`, làm mất chữ `M`/`S`; bản này luôn cắt một vòng và kiểm tra tỉ lệ rộng/cao.
- `rule_crossing_spans` 198 → 195 (JIS p2, p8, p10). Render 0 trang đổi ảnh. 0 kiểm tra hồi quy ở cả ba chế độ.
- `_e2e`: 4 trang JIS đổi ảnh. Phép ánh xạ bỏ số khoanh tròn mà bản dịch đóng băng đã chép (`①Kiểu` → `Kiểu`), vì số gốc nay được giữ trên ảnh. Kết quả: vòng số là ảnh gốc, nhãn chữ có thêm chỗ nên vẽ to hơn, và `③Stroke` ở JIS p2 (trước chưa dịch) nhận quy tắc lặp thành `Hành trình`. JIS p8 có 2 chỉ số WORSE:
  - `cohort_spread` 0.096 → 0.151: ô hẹp `③Hành trình` vẫn nhỏ trong khi các nhãn cùng hàng to lên.
  - `family_mix` 2 → 3: tiêu đề `Cỡ nòng(mm)` nay vẽ đậm, đúng bản gốc.

Nhãn chữ dọc trên trang scan (ứng viên so với `core-r3_d53fbf4`, cả `_prep` lẫn `_e2e`):
- `required_unspanned` 37 → 30: NASA p54 8 → 3 (còn 3 nhãn chéo ~40°), JIS p11 2 → 0. 0 kiểm tra hồi quy.
- `e2e` chỉ đổi ảnh NASA p54, cả hai vùng tốt hơn hoặc trung tính: nhãn trục trái vẽ lại to hơn, vệt mực sót trong khung xóa được xóa sạch. `required_uncovered` không đổi vì bản dịch đóng băng chưa có mục cho các vùng chữ dọc mới (đã dịch thử p54 bằng `span_ids` của các vùng này: dựng ảnh không cảnh báo, chữ xoay đúng).
- `remap_changed` 0 → 1 (`WORSE` có chủ đích): vùng chữ rác của lớp OCR cũ dưới nhãn dọc đã bị thay.
- Thời gian prepare: JIS 72 → 81 giây, AirTAC và các bộ khác không đổi; NASA 4 → 11 giây (`SLOWER`, chấp nhận: cả 2 trang NASA đều là biểu đồ có nhãn dọc thật, phải chạy lượt OCR cả trang xoay). Lần thử đầu OCR xoay cả trang mọi trang scan làm JIS 72 → 242 giây; bộ phát hiện chữ dọc + ảnh khảm làm cổng đã gỡ chi phí đó.
- Renderer nới khung nhãn dọc lấy từ vùng chữ OCR (chữ dịch trước đó nhỏ hơn chữ gốc): bộ `core` (render, so với `core-r3_1ac4f9d`) và bộ `native` (so với `native_d53fbf4`) không đổi điểm ảnh nào, vì bản dịch đóng băng chưa có mục nào như vậy. Dịch thử NASA p54 bằng `span_ids` của nhãn dọc: cỡ chữ 28–35 → 43–55px, không cảnh báo, không lấn trục biểu đồ.
- 3 nhãn chéo ~40° để lại: khung chữ nhật thẳng trục của chúng chứa đường cong biểu đồ, muốn xóa đúng cần xóa theo đa giác xoay.
- Kiểm tra thêm ngoài bộ đo: 20 trang NASA khác đọc thêm 7 nhãn trục thật, 0 dương tính giả; 7 trang scan t08/t11/t06 không thêm vùng chữ nào. Bộ `native` không có trang scan nên không bị ảnh hưởng.

`core-r3_dd6b5f1 → core-r3_1ac4f9d` (v0.3.0 → v0.4.0): 18 trang đổi ảnh, 26 chỉ số tốt lên, 1 `WORSE` đã biết (`misumi/p2` `family_mix` 6 → 7, có từ 690842b), 0 kiểm tra hồi quy. Ảnh so sánh tiêu biểu: `no-upload-dev\bench\scratch\v0.3.0_vs_v0.4.0.png`.

- `required_unspanned` 41 (r2) → 37 (r3) chỉ do cách tính mới (vùng chữ chứa vùng đáp án cũng được đọc): Misumi 6 → 3 (ô gộp vẫn đọc được chữ), NASA p54 9 → 8.
- Ứng viên so với `core-r3_c1a82bc`: 10 trang JIS đổi ảnh, 14 chỉ số tốt lên, 0 xấu đi, 0 kiểm tra hồi quy, 0 `SLOWER`. Bộ `native` không đổi điểm ảnh nào. Đã xem mọi ảnh ghép: 39 nhãn được tách (36 `Thru.hole`, 3 `Stroke≤100`/`Stroke>100`), mã và số giữ nguyên; `NO.` → `STT`, `Without`+`magnet` → `Không nam châm`, `CB: CBtype` → `CB: Loại CB`.
- Lần chạy thử đầu làm render JIS chậm 27 → 41 giây (khớp lỏng dựng lại biểu thức cho từng cặp khóa–vùng chữ); đã sửa bằng bộ nhớ đệm, `compare` hết báo `SLOWER`.
- 10 vùng JIS còn tiếng Anh: 4 do OCR đọc sai (`AB+8troke`, `AtStroke`, `Bore sizelltem,`, `magne`), 5 chưa có quy tắc dịch trong dữ liệu đóng băng (`F+Stroke+Adjustable…`), 1 chủ ý không tách (`Thru.hole:Φ6.8` OCR sót `Φ`).

### 7.0 Mốc `core-r2` (dữ liệu `core` + đáp án 1235 vùng)

Mốc này dùng tới khi có `core-r3`. Engine của 5b93e28 giống hệt 690842b (chỉ khác `dev/` và README).

| Kết quả | rule_cross | shrunk | spread | OVERFLOW | TINY | outside_px | required_unspanned | required_uncovered | Kiểm tra | Lỗi mở (xfail) |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | :-: | :-: |
| `core-r2_dd6b5f1` (v0.3.0) | 200 | 12 | 0.134 | 1 | 15 | 131 | 41 | 57 | 9/12 | 12 còn hỏng |
| `core-r2_5b93e28` | 200 | 8 | 0.120 | 0 | 5 | 114 | 41 | 55 | 12/12 | 12 còn hỏng |
| `core-r2_dd6b5f1_prep` (v0.3.0) | 212 | | | | | | 46 | | 2/7 | 7 còn hỏng |
| `core-r2_5b93e28_prep` | 200 | | | | | | 41 | | 7/7 | 7 còn hỏng |

- Hai chỉ số đáp án tự thấy cải tiến của 690842b mà không cần kiểm tra viết riêng: `required_unspanned` khi prepare lại 46 → 41 (JIS p1 2 → 0, p7 5 → 2: tách `|` trả lại chữ đúng cho ô), `required_uncovered` 57 → 55 (JIS p4, p8: nhãn không còn tràn hay rơi khỏi khung).
- 41 vùng prepare không đọc được: JHF p42 18 (nhãn CAD vector), NASA p54 9 (OCR cũ rác, nhãn xoay/chéo), Misumi 6 (icon raster, ô gộp), JIS 5 (nhãn trục xoay, ký hiệu dính chữ, OCR sai), AirTAC 2 (ô gộp, nhãn sót), JHF p9 1 (nhãn `("-H" OPTION SHOWN)` dạng vector).
- 55 vùng còn tiếng Anh trên ảnh: JIS 48 (`Thru.hole`, `Stroke<100`, `Without magnet` dính trong vùng chữ lớn hơn nên quy tắc `repeat` không khớp), NASA p54 3 nhãn chéo, Misumi 3 icon, AirTAC p9 1.
- 12 lỗi mở ghi bằng `xfail` trong `bench_expectations.json`; sửa được lỗi nào thì `compare` báo XPASS.

**Trọn đường đi (`--e2e`) và thời gian.** Engine của 5f1400e giống hệt 5b93e28: `core-r2_5b93e28 → core-r2_5f1400e` không đổi điểm ảnh nào.

| Kết quả | shrunk | OVERFLOW | TINY | outside_px | pdf_pipes | required_unspanned | required_uncovered | remap_lost | remap_changed | Kiểm tra | prepare_s | render_s | build_pdf_s |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | :-: | --: | --: | --: |
| `core-r2_5f1400e` (render) | 8 | 0 | 5 | 114 | 2 | 41 | 55 | | | 12/12 | | 47.5 | 35.1 |
| `core-r2_dd6b5f1_e2e` (v0.3.0) | 13 | 2 | 16 | 131 | 23 | 46 | 61 | 2 | 2 | 3/12 | 102.5 | 49.5 | 31.1 |
| `core-r2_5f1400e_e2e` | 8 | 0 | 5 | 114 | 2 | 41 | 55 | 0 | 0 | 12/12 | 94.7 | 44.1 | 28.3 |

- `core-r2_5f1400e_e2e` trùng hệt bản render đóng băng: phép ánh xạ không tự gây sai lệch.
- `dd6b5f1_e2e → 5f1400e_e2e` cho thấy trọn tác động của bản sửa prepare ở 690842b trên trang cuối:
  - JIS p7 có 2 mục mất (v0.3.0 gộp `Bore size\Item|` nên ô tiêu đề còn tiếng Anh); p1, p4, p8 có thêm vùng được dịch, nên `required_uncovered` 61 → 55.
  - `|` lọt vào lớp chữ PDF 23 → 2.
  - Đã xem ảnh ghép của 17 trang đổi ảnh. 2 `WORSE` là các lỗi đã biết từ trước: `jis/p11` `rule_crossing_spans` và `misumi/p2` `family_mix`.
- Thời gian (máy phát triển, Windows 10): cả bộ khoảng 95–100 giây prepare, 45–50 giây render, 30–35 giây build-pdf.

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
