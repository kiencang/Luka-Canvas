# Benchmark hồi quy của Luka-Canvas

Tệp này là **mục lục** của bộ benchmark dùng để biết mỗi thay đổi trong `tools\src\` có thật sự cải tiến so với phiên bản trước hay không. Chỉ dành cho việc **phát triển công cụ** (xem [DEVELOPMENT.md](DEVELOPMENT.md)); khi dịch tài liệu thì không đọc tệp này.

## Chỗ lưu (đừng lưu vào `output\` hay `work\`)
`output\` và `work\` bị dọn mỗi lần dịch tài liệu mới. Dữ liệu benchmark nằm ở **`no-upload-dev\bench\`** (thư mục cục bộ, bị gitignore, giữ lâu dài). Số liệu tóm tắt nhỏ được sao thêm vào **`dev\benchmarks\*.json`** (có trong git) để không mất khi máy khác không có `no-upload-dev\`.

```text
no-upload-dev\bench\
  suite-multi\t01..t11, t06b   # 19 trang thử đã prepare + translations\ (dữ liệu vào, không có ảnh render)
  jis-acq\                      # catalog AirTAC ACQ 14 trang
    JIS-Cylinder-ACQ-Series-test.pdf
    work\                       # prepare + translations\ + glossary.md + repeat.json (dùng lại để render)
  results\<nhãn>\               # kết quả theo phiên bản: metrics.json, snap\ (ảnh trang), PDF, meta.json
no-upload-dev\test-pdf\         # 11 PDF nguồn của suite-multi
```

Mỗi thư mục trong `results\` có `meta.json` ghi **phiên bản/commit**, tài liệu và ghi chú. Nhãn có dạng `<bộ>_<commit hoặc vX.Y.Z>`.

## Các bộ benchmark
| Bộ | Tài liệu | Dữ liệu vào |
| :-- | :-- | :-- |
| `multi` | 19 trang chọn từ 11 PDF phức tạp: t01 Festo CDC, t02 AutomationDirect T1H, t03 Mitsubishi FX3U, t04 Omron G5, t05 SureServo ch2 (trang 4, 6, 15), t06/t06b NSK (t06b = trang 50 prepare lại sau sửa `/Rotate`), t07 Infineon, t08 và t11 scan quân sự Hoa Kỳ, t09 Bucher HDS06, t10 Bucher WV06 | `bench\suite-multi\` |
| `jis` | Catalog AirTAC ACQ 14 trang (toàn bộ là scan/OCR) | `bench\jis-acq\work\` |

Lưu ý: bản dịch (`translations\`) của `multi` giữ nguyên qua các lần đo, trừ `t05` trang 15 chuyển sang quy tắc `repeat` từ `multi_b49978d` (12 mục thay vì 61), nên **số mục không so trực tiếp được giữa trước/sau mốc đó**; so các chỉ số khác.

## Kết quả theo phiên bản
`mục co` = số mục vẽ nhỏ hơn 80% cỡ gốc; `chênh` = độ chênh cỡ chữ trong nhóm (thấp hơn là đều hơn); `trộn font` = nhóm trộn font thường/hẹp.

| Nhãn (`results\`) | Mã | Mục | Mục co | Chênh | Trộn font | TINY_FONT | Lỗi |
| :-- | :-- | --: | --: | --: | --: | --: | --: |
| `multi_49db2f9` | 49db2f9 (mốc) | 452 | 8 | 0.119 | 20 | 5 | 5 |
| `multi_step1-uncommitted` | trung gian, chưa commit | 452 | 8 | 0.115 | 19 | 8 | 5 |
| `multi_56b739b` | 56b739b | 452 | 2 | 0.073 | 13 | 0 | 5 |
| `multi_91ab525` | 91ab525 | 449 | 0 | 0.061 | 13 | 0 | 8 (*) |
| `multi_b49978d` | b49978d | 400 | 0 | 0.062 | 13 | 0 | 8 (*) |
| `jis_b49978d` | b49978d (mốc đầu của `jis`) | 285 | 6 | 0.141 | 16 | 7 | 0 |
| `multi_dd6b5f1-wip` | dd6b5f1 + tách OCR tại `\|`, nhãn đơn dòng nén ngang (chưa commit) | 400 | 0 | 0.062 | 13 | 0 | 8 (*) |
| `jis_dd6b5f1-wip` | như trên | 285 | 5 | 0.128 | 15 | 2 | 0 |

`jis_b49978d` còn 1 `OVERFLOW`; `jis_dd6b5f1-wip` không còn. Phần tách vùng chữ OCR chỉ đổi bước prepare nên hai dòng `-wip` chưa phản ánh (dữ liệu vào được prepare từ trước); kết quả đo riêng ghi trong `meta.json` của `jis_dd6b5f1-wip`.

(*) Toàn bộ là `GROUP_SPREAD` trên NSK trang 6: các mục gộp nhãn rải rác do người dịch viết trước đây, nay bị chặn đúng chủ đích; không phải lỗi mới của công cụ.

Mốc `multi_49db2f9` được xác định theo thứ tự công việc (trước các đợt Wave 2) chứ không chạy lại trên commit đó.

### Catalog JIS ở mức PDF thành phẩm
`results\jis_v0.2.2\` giữ hai PDF dịch cũ (01/12/2026, mã v0.2.2 hoặc ngay trước) — **không còn JSON dịch nên không render lại được**, chỉ so được ở mức PDF:

| PDF | Ký tự trong lớp chữ | NUL (`\x00`) |
| :-- | --: | --: |
| `jis_v0.2.2` lần 1 | 36901 | 32 |
| `jis_v0.2.2` lần 2 | 37859 | 29 |
| `jis_b49978d` | 33579 | 0 |

Trang 5 xem cạnh nhau: bố cục tương đương; bản mới có vài nhãn `AB+Hành trình` ngắt dòng ra ngoài khung (điểm yếu còn mở: nhãn kích thước dài hơn khung gốc).

## Cách chạy lại và thêm mốc mới
1. Build lại exe: `.\tools\build_tool.ps1`.
2. Đo (từ thư mục gốc dự án):

```powershell
python dev\layout_metrics.py --work no-upload-dev\bench\suite-multi --glob "t*" --exclude t06 --out no-upload-dev\bench\results\multi_<commit>\metrics.json --render --snap no-upload-dev\bench\results\multi_<commit>\snap
python dev\layout_metrics.py --work no-upload-dev\bench\jis-acq --glob "work" --out no-upload-dev\bench\results\jis_<commit>\metrics.json --render --snap no-upload-dev\bench\results\jis_<commit>\snap
```

3. Với `jis`, nếu muốn có PDF: sao `jis-acq\work` sang thư mục tạm rồi chạy `render_pdf.ps1 -Action BuildPdf` (không dùng `-CleanDir` trên bản gốc).
4. Tạo `meta.json` (phiên bản/commit, ghi chú), sao `metrics.json` sang `dev\benchmarks\<nhãn>.json`, thêm một dòng vào bảng trên.
5. So với dòng ngay trước và dòng hiện hành. **Không ghi đè** thư mục `results\` cũ; mỗi phiên bản một thư mục mới.
6. Khi sửa `render_engine.py`, một cải tiến chỉ được coi là thật nếu các chỉ số trên không xấu đi (hoặc nếu xấu đi thì có lý do ghi trong `meta.json`) và đã xem bằng mắt các trang có thay đổi.
