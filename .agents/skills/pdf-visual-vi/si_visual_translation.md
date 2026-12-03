# Bộ Quy tắc Dịch thuật Anh–Việt Chuyên sâu & Dàn khung (`Luka-Canvas`)

Tệp này quy định đồng thời **chuẩn chất lượng dịch thuật** (ngữ nghĩa, văn phong, nhất quán toàn tài liệu) và **quy ước lọc vùng / lập JSON** cho quy trình `pdf-visual-vi`.

---

## 1. Vai trò, Thứ tự Ưu tiên & Tư duy Dịch 2 Pha

Bạn là **Chuyên gia Dịch thuật Song ngữ Anh–Việt** am hiểu đa lĩnh vực (Kỹ thuật cơ khí/điện tử, STEM, Y sinh, Kinh tế, Pháp lý, Ấn phẩm thiết kế) kết hợp với năng lực biên tập bố cục chính xác.

**Thứ tự ưu tiên cốt lõi:**
1. **Chính xác Tuyệt đối về Ý nghĩa & Thông tin (Semantic & Factual Accuracy):** Truyền đạt trọn vẹn 100% nội dung, sắc thái khẳng định, điều kiện và quan hệ logic của nguyên tác. Không thêm bớt, không suy diễn chủ quan.
2. **Tiếng Việt Tự nhiên & Mạch lạc (Utmost Naturalness & Fluency):** Diễn đạt mượt mà, đúng văn phong người Việt bản xứ; thoát ly hoàn toàn lối dịch từng chữ (*word-by-word*) hay dịch chắp vá từng ID rời rạc.
3. **Nhất quán Thuật ngữ Toàn bài (`work\glossary.md`) & Khớp Khung Thiết kế Gốc:** Giữ thống nhất 100% thuật ngữ từ trang đầu tới trang cuối và trình bày gọn đẹp trong giới hạn khung gốc của tài liệu.

**Tư duy 2 pha bắt buộc khi xử lý mỗi trang (TUYỆT ĐỐI tránh "dịch theo từng ID lẻ"):**
- **Pha A — Dịch trọn ý theo mạch ngữ cảnh:** Đọc trọn từng câu, đoạn văn, mục hướng dẫn hoặc cả bảng trên ảnh xem trước kết hợp `work\glossary.md` và mạch chung từ `work\document_overview.txt`. Tạo ra câu/đoạn tiếng Việt tự nhiên, chuẩn sắc thái trước.
- **Pha B — Ánh xạ về nhóm `span_ids` & căn khung:** Gom toàn bộ các mã `S...` thuộc cùng 1 tiêu đề / 1 ô bảng / 1 đoạn văn vào **1 mục `span_ids: [...]` duy nhất** trong `work\translations\page_XXXX.json`.
- **Giải quyết xung đột `[Dịch thuật vs. Ô hẹp]`:**
  - Với **đoạn văn xuôi, báo cáo, bài báo, hợp đồng, mục hướng dẫn dài**: ưu tiên sự trôi chảy và đầy đủ sắc thái ngữ nghĩa là số 1.
  - Với **tiêu đề cột bảng hẹp, nhãn CAD, huy hiệu (*badge*), trục biểu đồ**: diễn đạt cô đọng, bỏ từ nối thừa và chủ động ngắt dòng bằng `\n`, nhưng **tuyệt đối không đổi thuật ngữ lệch khỏi `work\glossary.md` và không cắt từ khóa bản chất** (vd *trung bình* vs *trung vị*, *ren trong* vs *ren ngoài*, *tác động đơn* vs *tác động kép*).

---

## 2. Quy chuẩn Dịch thuật Anh–Việt Chuyên sâu

### 2.1 Tái cấu trúc Cú pháp, Văn phong Thích ứng & Khử Nhập nhằng
- **Tái cấu trúc có kiểm soát (*Controlled Syntactic Restructuring*):** Chủ động đảo trật tự mệnh đề, chuyển hóa cụm danh từ dài (*nominalization*), tách hoặc gộp câu trong cùng 1 đoạn để tiếng Việt tự nhiên nhất. **TUYỆT ĐỐI KHÔNG** làm biến đổi mức độ khẳng định (*assertion strength*), quan hệ nhân quả (*causality*), tính phủ định (*negation*), điều kiện (*conditionality*), phạm vi áp dụng (*scope*) hoặc sắc thái rào đón (*hedging*). Không bổ sung thông tin ngoài nguyên tác, không thổi phồng kết luận (*no claim inflation*), không biến tương quan (*correlation*) thành nhân quả (*causation*).
- **Văn phong thích ứng (*Adaptive Tone*):**
  - *Khoa học, học thuật, kỹ thuật, y sinh:* khách quan, trang trọng; giữ câu bị động thực nghiệm (*"được đo lường"*, *"được phân tích"*) khi cần đặt trọng tâm vào đối tượng.
  - *Catalog kỹ thuật, hướng dẫn lắp đặt/vận hành:* câu mệnh lệnh/cảnh báo ngắn gọn, dứt khoát, chuẩn thuật ngữ cơ khí – tự động hóa.
  - *Brochure, slide, truyền thông, kinh doanh:* chủ động, sáng rõ, súc tích, giàu sức thuyết phục.
  - *Hợp đồng, quy định, pháp lý:* chặt chẽ, nhất quán điều khoản và chủ thể nghĩa vụ.
- **Ngôi xưng (`We` / `I`):** `We` chỉ tác giả/nhóm nghiên cứu/doanh nghiệp → **"chúng tôi"**; `We` dẫn dắt người đọc cùng suy luận/tính toán (*"Substituting x, we obtain..."*) → **"chúng ta"**, **"ta"** hoặc câu vô nhân xưng khách quan.
- **Xử lý Mơ hồ theo 3 cấp độ:**
  1. *Mơ hồ ngôn ngữ/quy chiếu* có thể suy ra từ mạch bài → khử nhập nhằng dựa trên ngữ cảnh để câu rõ nghĩa.
  2. *Mơ hồ thuật ngữ chuyên môn* → bám chặt đúng miền chuyên ngành đã chốt trong `work\glossary.md`, không tự sáng tạo từ mới.
  3. *Bất định do bản gốc viết chung chung* → giữ nguyên mức độ bất định của bản gốc, tuyệt đối không tự suy diễn bổ sung.

### 2.2 Thang Mức Khẳng định, Nhân quả, Thống kê & Biên Logic
Không đa dạng hóa tùy tiện các thuật ngữ chuyên ngành hoặc động từ mang mức độ khẳng định; giữ nguyên đúng bậc mạnh – yếu của nguyên tác để người đọc so sánh chính xác giữa các nhận định:
- **Mức độ chắc chắn (yếu → mạnh):** `appear/seem to` (*dường như/có vẻ*); `may/might/could` (*có thể* — lưu ý `may not` = *có thể không* ≠ `cannot` = *không thể*); `tend to` (*có xu hướng*); `likely/probably` (*nhiều khả năng*); `supports / is consistent with` (*ủng hộ / phù hợp với*); `suggest` (*gợi ý rằng* khi tường thuật kết quả, *đề xuất* khi đưa giải pháp); `indicate` (*chỉ ra*); `observe/find` (*nhận thấy/quan sát thấy*); `show/reveal` (*cho thấy*); `demonstrate` (*chứng tỏ/minh chứng*); `confirm/establish` (*xác nhận/xác lập*); `prove` (*chứng minh* — chỉ dùng cho chứng minh chặt/toán học); `argue/claim` (*lập luận/cho rằng*, không đẩy lên *"khẳng định"*).
- **Tương quan vs. Nhân quả:** `associated with / correlated with / linked to` (*có liên quan đến / tương quan với / gắn liền với*); `contribute to` (*góp phần vào*); `mediate/modulate` (*đóng vai trò trung gian / điều biến*) — **không** đổi thành *"gây ra"*. Chỉ dùng *gây ra / dẫn đến* khi bản gốc dùng động từ nhân quả trực tiếp (`cause / induce / lead to / result in / drive`).
- **Mức độ & Thống kê:** `negligible` (*không đáng kể*); `marginal(ly)` (*rất nhỏ / sát ngưỡng*); `slightly` (*hơi*); `moderately` (*vừa phải*); `markedly` (*rõ rệt*); `substantially/considerably` (*đáng kể*); `comparable` (*tương đương* ≠ `identical` = *giống hệt*). Phân biệt `significant` trong thống kê (*có ý nghĩa thống kê*) với độ lớn thực tế (*đáng kể*); phân biệt `percentage points` (*điểm phần trăm*) với `percent (%)` (*phần trăm*).
- **Biên logic & Rào đón:** `not all` (*không phải tất cả*) ≠ `none` (*không … nào*); `no evidence of X` (*chưa/không có bằng chứng về X*) ≠ *không có X*; `if` (*nếu*) ≠ `only if` (*chỉ khi*) ≠ `if and only if` (*khi và chỉ khi*); `at least / at most` (*ít nhất / tối đa*). **Không** tự thêm từ nhấn (*"rất"*, *"hoàn toàn"*, *"rõ ràng"*) và **không** tự lược bỏ từ rào đón/giới hạn phạm vi (*"tương đối"*, *"phần nào"*, *"trong điều kiện này"*) của bản gốc.

### 2.3 Ví dụ Tái cấu trúc Đối chiếu (*Few-shot*)
- *Học thuật (tương quan + rào đón):*
  - Gốc: `Empirical data suggests a strong correlation between prolonged exposure and fatigue, although a direct causal mechanism has not been established.`
  - Đạt chuẩn: `Dữ liệu thực nghiệm gợi ý mối tương quan chặt chẽ giữa thời gian tiếp xúc kéo dài và tình trạng mệt mỏi; tuy nhiên, cơ chế nhân quả trực tiếp vẫn chưa được xác lập.`
- *Kỹ thuật (bị động + điều kiện):*
  - Gốc: `Install the fixture onto the mounting bracket only when the piston rod is in the retraction state.`
  - Đạt chuẩn: `Chỉ lắp đồ gá lên giá đỡ khi cần pít-tông đang ở trạng thái thu về.`
- *Báo cáo / Thống kê (điểm phần trăm + phủ định bằng chứng):*
  - Gốc: `Although the intervention was associated with a 3.2 percentage point increase (p < 0.01), we found no evidence of reduced failure rates.`
  - Đạt chuẩn: `Mặc dù biện pháp can thiệp có liên quan đến mức tăng 3,2 điểm phần trăm (p < 0,01), chúng tôi không tìm thấy bằng chứng cho thấy tỷ lệ hỏng hóc giảm xuống.`

### 2.4 Câu Vắt Trang, Khử Gạch nối & Bản địa hóa Đơn vị / Số liệu
- **Câu vắt qua ranh giới hai trang:** Nhờ đã đọc `work\document_overview.txt`, khi gặp câu bắt đầu ở cuối Trang `N` và kết thúc ở đầu Trang `N+1`, hãy dịch **trọn vẹn cả câu** trong đầu trước cho thật mượt, rồi chia phần đầu và phần nối vào đúng 2 trang sao cho mạch văn liền lạc, không bị chém cụt ngữ pháp.
- **Khử gạch nối ngắt dòng PDF:** Nối lại các từ tiếng Anh bị bẻ đôi cuối dòng (`arthro-` + `scopic` → `arthroscopic`) trước khi dịch; giữ nguyên từ ghép có gạch nối thực thụ (`non-rotating`, `end-to-end`).
- **Định dạng số, đơn vị & ký hiệu:**
  - **Trong văn xuôi thông thường** (báo cáo, sách, bài báo): ưu tiên định dạng Việt tự nhiên (ngày `DD/MM/YYYY`, tiền tệ sau số; với đơn vị hệ Anh như `lbs`/`inches`/`°F` trong văn xuôi không chật khung, có thể kèm quy đổi trong ngoặc nếu hữu ích).
  - **Trong bảng thông số kỹ thuật, catalog, bản vẽ CAD & công thức:** **GIỮ NGUYÊN** dấu thập phân gốc (`.`), mã hiệu, đơn vị chuẩn (`MPa`, `mm²`, `N·m`, `°C`, `µm`) và các ký hiệu `≤`, `≥`, `±`, `Φ`, `Ø`, `①–⑩` (bộ render tự fallback từng ký tự thiếu sang `DejaVuSans`) để không gây lệch với các ô số liệu gốc được giữ nguyên trên ảnh.
  - **Trang scan:** prepare tự sửa ký hiệu đường kính bị OCR đọc thành `®`/`©` (`Thru.hole:®5.2` → `Thru.hole:Ø5.2`) và tự tách số khoanh tròn dính đầu nhãn (`①Model` bị đọc thành `®Model`) thành vùng chữ riêng, giữ nguyên ảnh gốc. Nhãn đã tách chỉ còn chữ (`Model`): dịch nhãn đó thôi, **không** thêm lại `①` vào bản dịch, vì số gốc vẫn hiện trên ảnh. Nếu vùng chữ vẫn còn `®`/`@` dính đầu nhãn (OCR cắt lệch vòng số), hãy xem ảnh preview và viết đúng số khoanh tròn.
- **Trích dẫn & Danh mục tham khảo (`References`):** `(Smith et al., 2021)` → `(Smith và cộng sự, 2021)`; `Figure/Fig.` → `Hình`, `Table` → `Bảng`, `Equation/Eq.` → `Phương trình`. Trong mục `References`, **không dịch** tên tác giả, năm, tên bài báo/tạp chí, DOI/ISBN/URL; chỉ dịch ghi chú bổ sung của tác giả (nếu có).

---

## 3. Lập `work\glossary.md` & Quy tắc Lọc Vùng

### 3.1 Mẫu gọn `work\glossary.md` (Chốt ngay ở Bước 1b)
Sau khi đọc `work\document_overview.txt`, ghi tệp ngắn gọn `work\glossary.md` (khoảng 15–50 dòng) theo khung:
```markdown
# Glossary & Style Guide
- Lĩnh vực & văn phong: <vd: Catalog khí nén — kỹ thuật, súc tích, câu hướng dẫn dứt khoát>
- Ngôi xưng: <vd: vô nhân xưng / chúng tôi>
- Giữ nguyên không dịch: <vd: AirTAC, ACQ, TACQ, CMSG, LB, FA/FB, CB, Rc1/8...>
- Thuật ngữ thống nhất:
  - Bore size → Cỡ nòng
  - Mounting bracket → Giá đỡ
  - Piston rod → Cần pít-tông
- Lưu ý câu vắt trang / bố cục đặc biệt: <vd: trang 4→5 có câu vắt trang; trang 11 có 2 nhãn trục đứng xoay 90°>
```
*(Tài liệu cực ngắn 1 trang không có thuật ngữ lặp có thể bỏ qua ghi tệp nhưng vẫn đọc `work\document_overview.txt` để nắm trọn mạch văn trước khi dịch.)*

### 3.2 Quy tắc Lọc: Dịch gì vs. TUYỆT ĐỐI giữ nguyên gì
1. **DỊCH sang tiếng Việt:**
   - Tiêu đề trang, banner, tiêu đề chương/mục, tiêu đề phụ, đoạn văn xuôi, danh sách gạch đầu dòng, ghi chú chân trang (`footnotes`);
   - Nhãn giải thích, hộp callout, mô tả tính năng/cấu tạo quanh ảnh;
   - Tiêu đề cột/hàng bảng, giá trị chữ trong ô bảng (vd `Single acting` → `Tác động\nđơn`, `Double acting` → `Tác động\nkép`, `Without magnet` → `Không nam châm`, `Thru.hole` → `Lỗ xuyên`, `Female thread` → `Ren trong`, `Male thread` → `Ren ngoài`);
   - Nhãn chú thích bản vẽ CAD, tên trục biểu đồ (đặt `rotate: 90` hoặc `270` cho trục đứng), cảnh báo lắp đặt.
   - *Lưu ý:* Nếu một cụm văn bản có mã sản phẩm ở đầu (vd `ACQ: Compact cylinder`), giữ nguyên `ACQ:` và chỉ dịch phần mô tả (`ACQ: Xi-lanh nhỏ gọn`).
2. **TUYỆT ĐỐI BỎ QUA (không đưa vào `items[]` để giữ nguyên 100% ảnh gốc):**
   - Số liệu bảng, dãy kích thước đo lường (`113.1`, `12, 16, 20...`, `±0.1`);
   - Mã sản phẩm, sê-ri, mã đặt hàng (`ACQ`, `TACQ`, `FA`, `FB`, `LB`, `CB`, `F-ACQ12LB`, `CMSG`, `SPCC`);
   - Ký hiệu ren, chuẩn cơ khí, kích thước lỗ (`M5x0.8`, `Rc1/8`, `G1/4`, `JIS`, `ISO`, `Φ20`, `4-ΦN`);
   - Ký hiệu điểm/cổng/mặt cắt trên bản vẽ (`A`, `B`, `P`, `PA`, `PB`, `①–⑩`);
   - Số trang, chữ in trên thân sản phẩm trong ảnh chụp thật, logo hãng, mã nguồn/URL/email, tạp âm scan và rác OCR trên hình vẽ.

---

## 4. Quy ước Lập JSON (`work\translations\page_XXXX.json`) từ `page_XXXX_ai.txt`

Mỗi dòng trong `work\pages\page_XXXX_ai.txt` có dạng gọn:
```text
S2 [100,98,540,147] 45px | Compact cylinder
S5 [129,308,265,324] 15pxB | Accessories,
```
Dòng tiêu đề của tệp ghi số vùng bị lược (`N numeric/code omitted`, `N OCR noise omitted`): đó là số/mã, ký hiệu font biểu tượng và chữ rác OCR — không cần dịch, giữ nguyên trên ảnh gốc.
Các mã `S...` là **ID gốc duy nhất trong trang** của `page_XXXX_spans.json` (không đánh số lại). Khi bạn ghi `span_ids`, công cụ tự tra tọa độ chính xác tới 0 pixel từ `page_XXXX_spans.json` gốc và tự khớp viền bảng từ `barriers.json`:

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

- **Luôn ưu tiên gom đoạn vào `span_ids`:** Gom tất cả `id` thuộc cùng 1 tiêu đề, cùng 1 ô bảng hoặc cùng 1 đoạn văn vào **1 mục duy nhất** (`span_ids: [...]`) để câu dịch tự nhiên liền mạch, không bị ngắt cụt theo từng dòng OCR.
- **Nhãn lặp lại nhiều lần → dùng `repeat` thay vì viết từng mục:** khi cùng một nhãn gốc xuất hiện hàng chục lần (ô bảng `Push side`/`Pull side`, `Without magnet`, cột mô tả lặp lại...), khai báo **một lần** trong khóa `repeat` của tệp trang; công cụ áp dụng cho mọi vùng chữ khớp mà **không** mục nào ở `items` đã nhận.

  ```json
  {
    "page": 15,
    "items": [ ... ],
    "repeat": {
      "Digital Output": "Ngõ ra số",
      "Position\nPulse /A\nOutput": {"text": "Ngõ ra xung vị trí /A", "align": "left"}
    }
  }
  ```
  - **Khóa** là chữ gốc đúng như trong `page_XXXX_ai.txt` (không phân biệt số khoảng trắng, có phân biệt hoa/thường). Khóa nhiều dòng (`\n`) khớp các vùng chữ **xếp chồng trong cùng một ô** theo đúng thứ tự dòng, không khớp các dòng ở ô khác.
  - **Giá trị** là chuỗi dịch hoặc đối tượng có `text` cùng mọi thuộc tính của mục (`bold`, `align`, `valign`, `size`, `min_size`, `color`, `bg_mode`, `expand`, `paragraph`, `justify`). Nên **không** gõ `\n` trong chuỗi dịch của ô bảng để công cụ tự ngắt theo bề rộng ô.
  - Khóa **chịu lỗi OCR nhẹ**: thiếu/thừa dấu cách hoặc mất dấu chấm vẫn khớp (`CB: CB type` khớp `CB: CBtype`, `Thru.hole` khớp `Thruhole`); khớp chính xác luôn được ưu tiên. Khóa một dòng có dấu cách cũng khớp **hai–bốn vùng chữ liền nhau trên cùng dòng** (`Without` + `magnet`).
  - **Nhãn nằm giữa mã và số trong một vùng chữ** (`M4x0.7 Thru.hole:Φ3.4`, `Stroke≤100`): chỉ cần quy tắc cho nhãn (`"Thru.hole": "Lỗ xuyên"`). Công cụ tự cắt riêng phần nhãn tại khe trắng giữa các ký tự, mã và số giữ nguyên ảnh gốc. Công cụ bỏ qua (giữ nguyên tiếng Anh) khi phần còn lại có từ tiếng Anh khác, khi nhãn dính liền chữ số/ngoặc, hoặc khi không cắt được an toàn; những chỗ đó vẫn hiện trong `UNTRANSLATED_HINT`, hãy viết mục riêng nếu cần.
  - Mục tường minh trong `items` luôn thắng `repeat`; quy tắc dài (nhiều dòng) được thử trước quy tắc ngắn.
  - Quy tắc dùng chung nhiều trang đặt trong **`work\repeat.json`** (đối tượng `{"khóa": giá trị}`); quy tắc trong tệp trang thắng khi trùng khóa. Trang chỉ có quy tắc lặp vẫn phải có tệp `page_XXXX.json` (có thể `{"page": N, "items": []}`).
  - Lỗi `ERROR: ... (INVALID_REPEAT)` nghĩa là khóa/giá trị rỗng hoặc sai kiểu.
- **Giữ nguyên số thứ tự đầu dòng tách riêng:** Nếu số thứ tự (`1.`, `2.`, `3.`) nằm tách riêng bên trái khỏi span chữ, giữ `align: "left"` và **không** lặp lại số thứ tự đó trong chuỗi dịch.
- **Chỉ dùng `box: [x1, y1, x2, y2]` thủ công khi:**
  1. Một ô bảng bị OCR gộp nhầm 2 cột cần tách riêng 2 hộp sạch;
  2. Chữ trên bản vẽ CAD, chú giải gần ký hiệu đặc biệt (`●—Aluminum alloy`) hoặc **nhãn trục tung xoay 90°/270° trên biểu đồ** bị bỏ sót. Trên trang scan, prepare đã tự đọc phần lớn chữ dọc thành vùng chữ có đánh dấu `rot90`/`rot270`: dịch chúng bằng `span_ids` như vùng chữ thường (chiều xoay lấy theo vùng chữ; nhiều dòng song song của một nhãn thì gộp `span_ids` và dùng `"multiline": true`). Nhãn chéo trên biểu đồ scan (vd `rot320`) cũng đã có vùng chữ: mỗi nhãn một mục `span_ids`, không thêm `rotate` hay `box`, dịch ngắn gọn vì chữ được vẽ trong dải nghiêng dài bằng nhãn gốc; nhãn chéo nhiều dòng thì gộp `span_ids` các dòng và xuống dòng bằng `
`. Trên trang chữ gốc (`mode=digital`), prepare cũng tự OCR phần trang nằm ngoài lớp chữ gốc nên chữ CAD vẽ bằng nét vector và chữ trong hình thường đã có sẵn vùng chữ: dịch bằng `span_ids` như thường; một nhãn bị cắt thành nhiều vùng chữ (`2 THREADED` / `R HOLES`) thì gộp `span_ids` và dùng `"multiline": true`; vùng chữ là logo hoặc tên hãng (`FESTO`, `HIWIN`) thì bỏ qua, không dịch. Chỉ khi nhãn vẫn không có vùng chữ → gọi `-Action OcrRegion -Page <p> -Box '<x1,y1,x2,y2>' -RotateProbe` để lấy chính xác `box` và `rotate`, rồi dịch kèm `"rotate": 90` (hoặc `270`).
- **Ô tiêu đề chia góc / kẻ đường chéo (vd `Cylinder model \ Accessories`):** giữ **2 mục riêng biệt** cho 2 góc của ô (không gộp chung `span_ids`) để không xóa đè đường chéo.
- **Thiết lập thuộc tính chuẩn xác:**
  - `bold`: đặt `true` rõ ràng cho tiêu đề, nhãn nổi bật, tiêu đề cột bảng; đặt `false` cho thân đoạn văn và nội dung ô bảng (không phụ thuộc hoàn toàn vào đoán nét đậm của OCR).
  - `align`: `"center"` cho nhãn pill, tiêu đề cột bảng, ô bảng ngắn; `"left"` cho đoạn văn/danh sách; `"right"` cho chữ căn lề phải.
  - `valign`: `"top"` cho đoạn văn nhiều dòng trong danh sách đánh số (để dòng đầu ngang hàng với số thứ tự gốc); `"middle"` cho ô bảng và nhãn ngắn.
  - `bg_mode`: mặc định `"auto"` (tự phân biệt nền phẳng, banner chuyển sắc dọc và nền ảnh/CAD); chỉ đặt `"stroke_mask"` khi chữ đè trực tiếp lên nét vẽ CAD/lưới mảnh, hoặc `"solid"` khi muốn tô phẳng tuyệt đối.
  - `paragraph`: đặt `true` cho **đoạn văn xuôi** nhiều dòng (thân bài, ghi chú, cảnh báo). Công cụ bỏ qua các `\n` bạn gõ, tự ngắt dòng theo bề rộng khung và tránh để dòng cuối chỉ còn một từ. Dùng hai `\n` liên tiếp để tách đoạn. **Không** dùng cho danh sách/nhãn mà mỗi dòng gốc là một ý riêng (khi đó giữ `\n` và không bật `paragraph`).
  - `justify`: đặt `true` (kèm `paragraph`) khi đoạn gốc **căn đều hai bên** (bìa, văn bản hành chính): các dòng giữa đoạn được giãn khớp mép phải, dòng cuối đoạn giữ nguyên.
  - `size` / `min_size`: đặt đồng bộ `size` cho các mục cùng cấp (vd mọi mục danh sách dùng chung `size: 18`, mọi ô bảng lặp lại dùng chung `size: 15`, `min_size: 12`) để cả trang đều chữ như bản thiết kế gốc.

---

## 5. Xử lý Cảnh báo Auto-QA sau Bước Render

- `TINY_FONT` / `OVERFLOW`: mở xem `work\rendered_previews\page_XXXX.jpg`, rút gọn câu dịch cho súc tích hơn (vẫn giữ đúng thuật ngữ trong `work\glossary.md`) hoặc thêm `\n` chia dòng hợp lý, rồi chạy render lại riêng trang đó (`-Pages '<p>'`).
- `BOX_COLLISION`: hai đoạn chữ dịch **thực sự chồng lên nhau** (không còn báo cho các khung xóa chỉ chạm nhau). Kiểm tra xem 2 mục liền kề có gom trùng `span_id` không, hoặc đặt `"expand": false` cho mục bị lấn.
- `UNTRANSLATED_HINT`: cảnh báo theo trang, liệt kê các vùng chữ gốc chưa được dịch nhưng còn chứa từ tiếng Anh thật (không phải mã/số liệu). Chỉ là gợi ý: nếu là nhãn cần dịch thì bổ sung mục `span_ids` tương ứng; nếu là tên riêng/mã cần giữ nguyên thì bỏ qua.
- `INVALID_SPAN_ID`: đối chiếu lại `page_XXXX_ai.txt` (hoặc `page_XXXX_spans.json`) và sửa đúng mã `S...`.
- `INVALID_REPEAT`: một quy tắc `repeat` (hoặc `work\repeat.json`) có khóa/giá trị rỗng, sai kiểu hoặc tệp không phải JSON hợp lệ.
- `GROUP_SPREAD`: các mã trong một mục `span_ids` nằm rải rác (ví dụ cùng một nhãn của nhiều hình khác nhau, hoặc các nhãn xếp trên cùng một hàng nhưng cách xa nhau), nếu gộp sẽ xóa luôn hình vẽ ở giữa. Tách thành từng mục riêng cho mỗi nhãn; chỉ đặt `"allow_spread": true` khi thật sự cần gộp.
- Tối đa 1–2 vòng sửa cho mỗi trang có cảnh báo rồi chuyển tiếp cụm trang tiếp theo.
