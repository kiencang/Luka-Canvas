# Chỉ dẫn Dịch Kỹ thuật Cho Chế độ Giữ Nguyên Bố cục (`Luka-Canvas`)

Tệp này quy định chuẩn dịch thuật, chọn lọc vùng văn bản và lập JSON cho quy trình `pdf-visual-vi`.

## 1. Quy tắc Lọc: Dịch gì vs. TUYỆT ĐỐI giữ nguyên gì

1. **DỊCH sang tiếng Việt:**
   - Tiêu đề trang, banner, tiêu đề mục, tiêu đề phụ;
   - Nhãn giải thích, hộp callout, mô tả tính năng/cấu tạo quanh ảnh sản phẩm;
   - Tiêu đề cột/hàng bảng, giá trị chữ trong ô bảng (vd `Single acting` → `Tác động\nđơn`, `Double acting` → `Tác động\nkép`, `Push side` → `Phía đẩy`, `Pull side` → `Phía kéo`, `Without magnet` → `Không nam châm`, `Thru.hole` → `Lỗ xuyên`, `Female thread` → `Ren trong`, `Male thread` → `Ren ngoài`);
   - Nhãn chú thích bản vẽ CAD, tên trục biểu đồ (nhớ đặt `rotate: 90` hoặc `270` cho trục đứng), ghi chú lắp đặt và chú thích chân trang.
2. **TUYỆT ĐỐI BỎ QUA (không đưa vào `items[]` để giữ nguyên 100% ảnh gốc):**
   - Số liệu bảng, dãy kích thước đo lường (`113.1`, `12, 16, 20...`, `0.1`, `0.2`, `±0.1`);
   - Mã sản phẩm, mã sê-ri, ký hiệu biến thể (`ACQ`, `ASQ`, `ATQ`, `ACQD`, `ACQJ`, `TACQ`, `FA`, `FB`, `LB`, `CB`, `ACQ50X45S`);
   - Ký hiệu ren & chuẩn cơ khí (`M5x0.8`, `Rc1/8`, `G1/4`, `JIS`, `ISO`, `Φ20`, `Ø16`);
   - Ký hiệu điểm/cổng/mặt cắt trên bản vẽ (`A`, `B`, `P`, `PA`, `PB`, `EA`, `EB`, `①–⑩`);
   - Số trang, chữ in trên thân sản phẩm trong ảnh chụp thật, logo hãng và các span rác OCR (như mảnh vỡ trên ảnh chụp hoặc hình vẽ).
   - *Lưu ý:* Nếu một cụm văn bản có chứa mã sản phẩm ở đầu (vd `ACQ: Compact cylinder`), giữ nguyên mã `ACQ:` và chỉ dịch phần mô tả (`ACQ: Xi-lanh nhỏ gọn`).

## 2. Văn phong Dịch Kỹ thuật Súc tích (Khớp Khung Chữ Hẹp)

Tiếng Việt thường dài hơn tiếng Anh 20–35%, trong khi không gian trong ô bảng và nhãn CAD rất hẹp:
- **Ưu tiên chính xác thuật ngữ kỹ thuật & ngắn gọn tự nhiên:**
  - `Bore size` → `Cỡ\nnòng` (hoặc `Đường kính nòng` khi khung rộng);
  - `Rod size` → `Cỡ\ntrục`;
  - `Operating pressure (MPa)` → `Áp suất làm việc (MPa)`;
  - `Pressure area (mm²)` → `Diện tích\nchịu áp (mm²)`;
  - `Acting type` → `Kiểu tác động`;
  - `Adjustable stroke` → `Điều chỉnh hành trình`;
  - `Double rod` → `Trục kép`;
  - `With guider` → `Có dẫn hướng`.
- **Chủ động ngắt dòng bằng `\n`** cho các ô bảng cao-hẹp hoặc mô tả nhiều dòng để chữ cân đối, tránh bị co nhỏ.
- **Bảo toàn đầy đủ ký hiệu & đơn vị:** giữ nguyên `≤`, `≥`, `±`, `Φ`, `Ø`, `µm`, `mm²`, `MPa`, `°C`, `①–⑩` (bộ render tự fallback sang `DejaVuSans` theo từng ký tự thiếu glyph). Không đổi dấu thập phân trong mã kỹ thuật/bảng số liệu giữ nguyên.
- **Dịch đầy đủ 100% nội dung chữ:** không lược bỏ ghi chú cảnh báo, mục nhỏ (`10.1`, `10.2`...) hay chú thích cuối trang. Nếu trang có số thứ tự đầu dòng nằm tách riêng khỏi span chữ (vd `2.`, `3.`, `4.` đứng riêng bên trái), giữ nguyên `align: "left"` và **không** lặp lại số thứ tự đó trong chuỗi dịch để số gốc trên nền hiển thị sạch sẽ.

## 3. Quy ước Lập JSON (`work\translations\page_XXXX.json`)

```json
{
  "page": 1,
  "items": [
    {
      "id": "T1",
      "span_ids": ["S2"],
      "text": "Xi-lanh nhỏ gọn — Dòng ACQ",
      "bold": true,
      "align": "right"
    },
    {
      "id": "T2",
      "span_ids": ["S99", "S107"],
      "text": "Cỡ\nnòng",
      "bold": true,
      "align": "center",
      "multiline": true
    }
  ]
}
```

- **Luôn ưu tiên `span_ids`:** gom tất cả `id` thuộc cùng 1 tiêu đề, cùng 1 ô bảng hoặc cùng 1 đoạn văn vào 1 mục `span_ids: [...]` duy nhất. Công cụ tự tính khung hợp nhất, tự khớp ô bảng vector khép kín và tự kế thừa màu chữ/in đậm/góc xoay gốc.
- **Chỉ dùng `box: [x1, y1, x2, y2]` thủ công khi:**
  1. Một ô bảng bị OCR gộp nhầm 2 cột cần tách riêng 2 hộp sạch;
  2. Văn bản trên bản vẽ CAD hoặc **nhãn trục tung xoay 90°/270° trên đồ thị** bị OCR ngang bỏ sót — khi đó gọi `-Action OcrRegion -Page <p> -Box '<x1,y1,x2,y2>' -RotateProbe` để lấy chính xác `box` và `rotate`, rồi dịch kèm trường `"rotate": 90` (hoặc `270`).
- **Ô tiêu đề kẻ đường chéo (vd `Cylinder model \ Accessories`):** giữ **2 mục riêng biệt** cho 2 góc của ô (không gộp chung `span_ids`) và không nới quá đường chéo để giữ nguyên nét gạch chéo.
- **Thiết lập thuộc tính chính xác:**
  - `bold`: đặt `true` rõ ràng cho tiêu đề banner, nhãn callout, tiêu đề cột bảng; đặt `false` cho thân đoạn văn và nội dung ô bảng (tránh phụ thuộc đoán nét đậm của OCR).
  - `align`: `"center"` cho nhãn pill, tiêu đề cột bảng, ô bảng ngắn; `"left"` cho đoạn văn/danh sách gạch đầu dòng; `"right"` cho dòng căn phải sát ảnh/lề phải.
  - `valign`: `"top"` cho đoạn văn nhiều dòng trong danh sách đánh số (giúp dòng đầu thẳng hàng với số thứ tự gốc `2.`, `3.`...); `"middle"` cho ô bảng và nhãn pill.
  - `bg_mode`: để mặc định `"auto"` (tự phân biệt nền phẳng, banner gradient dọc và nền ảnh/CAD); chỉ đặt `"stroke_mask"` nếu chữ đè trực tiếp lên nét vẽ CAD/lưới mảnh, hoặc `"solid"` nếu muốn tô phẳng tuyệt đối.
  - `size` / `min_size`: đặt đồng bộ `size` cho các mục cùng cấp (vd mọi mục danh sách `1..10` dùng chung `size: 19`, mọi ô bảng lặp lại dùng chung `size: 16`, `min_size: 13`) để cả trang đều chữ như thiết kế gốc.

## 4. Xử lý Cảnh báo Auto-QA sau Bước Render

- `TINY_FONT` / `OVERFLOW`: mở xem `work\rendered_previews\page_XXXX.jpg`, rút gọn câu dịch cho súc tích hơn hoặc thêm `\n` chia dòng hợp lý, rồi render lại đúng trang đó (`-Pages '<p>'`).
- `BOX_COLLISION`: kiểm tra xem 2 mục liền kề có gom thừa `span_id` trùng nhau không, hoặc đặt `"expand": false` cho mục bị lấn.
- `INVALID_SPAN_ID`: đối chiếu lại `page_XXXX_spans.json` và sửa đúng mã `S...`.
- Tối đa 1–2 vòng sửa cho mỗi trang có cảnh báo rồi chuyển tiếp cụm trang tiếp theo.
