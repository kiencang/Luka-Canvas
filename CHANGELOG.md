# Changelog

Tất cả những thay đổi đáng chú ý của dự án **Luka-Canvas** sẽ được ghi lại trong tệp này.

## [Unreleased]

## [0.6.3] - 2026-12-04
### Fixed
- **Nhãn dịch bằng `box` thủ công được xóa và vẽ như nhãn có `span_ids`:**
  - **Trước:** khi nhãn không có vùng chữ và người dịch khoanh `box` (cách hướng dẫn dịch cho phép, vd sau `OcrRegion`), bộ vẽ luôn tô phẳng cả khung. Trên trang scan, nền chấm và dải xám bị thay bằng mảng màu đặc (NASA p54: 4 nhãn chữ dọc). Trên bản vẽ, đường dẫn và đường kích thước chạy qua nhãn bị cắt (JHF p42). Màu chữ lấy mẫu từ khung ra xám nhạt.
  - **Nay:** mục `box` dùng các vùng chữ nằm trong khung (cắt theo khung) làm nguồn: lấy màu chữ gốc, xóa từng chữ trên nền scan và bản vẽ, nét vẽ giữ nguyên. Khung không chứa vùng chữ nào vẫn tô phẳng như cũ.
- **Khung thủ công dẹt, dài giữ một dòng:** `box` cao ≥ 42 px, không có `\n` và không có vùng chữ bên trong từng bị coi là chỗ cho hai dòng, nên chữ chỉ còn nửa cỡ (NASA p54 `TỐC ĐỘ MÒN`: 22 px). Nay khung rộng ≥ 3 lần cao giữ một dòng, chữ cao bằng nhãn gốc.
- **Màu chữ lấy mẫu từ lõi nét:** với chữ nhỏ, nét mảnh, viền mờ nhiều hơn lõi nét nên màu lấy mẫu ra xám. Nay lấy mẫu ưu tiên điểm ảnh đậm nhất.
- **Cắt ký tự rác khỏi lớp chữ OCR cũ của PDF scan:** lớp chữ có sẵn trong PDF scan cũ đọc chấm nền và đầu đường kẻ thành ký tự rác (`'"'' 'REGION OF`). Vùng chữ rộng ra theo, nên chữ dịch bị vẽ lệch khỏi dải trắng sau nhãn (NASA p54 `VÙNG TUỔI THỌ TĂNG CAO`). Nay prepare cắt các cụm toàn ký tự rác ở hai đầu dòng (và dấu rác dính vào từ kế tiếp), kèm phần chiều rộng của chúng. Dấu câu thật (`Note:`, `'90s`, `"Quoted"`) được giữ.

## [0.6.2] - 2026-12-04
### Fixed
- **Xóa nhãn trên bản vẽ chữ gốc không còn cắt cụt đường dẫn (leader):**
  - **Trước:** nhãn có vài nét vẽ lọt vào khung, như đầu leader, mũi tên của đường kích thước hay khung viền quanh nhãn, vẫn bị tô phẳng cả khung. Mỗi leader mất một đoạn ở đầu sát chữ. Ví dụ: 10 nhãn quanh hình servo Omron G5, mũi tên dưới `AF+Adjustable Stroke` (JIS p5), đầu đường dẫn của `Cylinder` (Misumi p2), leader chéo của `4-ΦN Thru.hole` (JIS p13).
  - **Nay:** nhãn như vậy được xóa theo từng chữ. Nét vẽ chạy ra ngoài khung giữ nguyên. Nếu không tách được chữ khỏi nét vẽ, bộ vẽ tô phẳng như cũ. Đoạn văn cũng giữ cách tô phẳng.
- **Chữ nhỏ, nét mảnh trên bản vẽ không còn sót mẩu:**
  - **Trước:** chữ cỡ ~13 px, như các chú thích quanh hình Omron, vỡ thành nhiều mẩu vài điểm ảnh. Các mẩu này bị bỏ qua như hạt giấy, hoặc chữ thường bị nhận nhầm là chấm nền. Kết quả là còn sót nguyên chữ "3" hay cả nhãn `External encoder connector (CN4)`.
  - **Nay:** trên giấy sạch, mọi nét màu chữ nằm trong vùng chữ đều được xóa.
- **Xóa hết những gì nằm trọn trong khung nhãn bản vẽ**, như cách tô phẳng vẫn làm. Ví dụ: dấu ngoặc cao bao quanh `(Nitrile Rubber)` (Misumi p2), chữ cái vùng chữ OCR bỏ sót. Nét nối vào một đường kẻ (leader gấp khúc từ vạch ngang) vẫn được giữ. Leader chéo mảnh được nhận liền một nét, không còn bị coi là các mẩu rời.

### Changed (benchmark, chỉ dành cho phát triển)
- **`erase_damage` không còn báo nhầm trên chữ rất nhỏ:**
  - **Trước:** chữ mảnh ~13 px vỡ thành nhiều mẩu ≤16 điểm ảnh và không được tính là nét chữ. Nhãn xóa sạch vẫn bị báo hỏng: 9 nhãn ở Omron p6, và mục mở Misumi p2.
  - **Nay:** trong vùng chữ, mẩu dài ra (không tròn như chấm nền) được tính là nét chữ. Viền mờ của chữ chỉ lấy điểm ảnh nhạt, không lấy đường kẻ đậm chạm chữ.
  - Mục mở `erase_damage` của Misumi p2 được đóng. Bộ `native` thêm kỳ vọng `erase_damage` = 0.

## [0.6.1] - 2026-12-04
### Fixed
- **Xóa chữ trên trang scan không còn để lại mảng tô phẳng và không cắt đường cong:** trước đây mỗi nhãn được xóa bằng một màu (hoặc dải chuyển màu) phủ cả khung. Trên giấy scan có hạt, chỗ xóa hiện thành mảng nhẵn khác hẳn nền. Trên nền chấm (NASA p54), mọi chấm trong khung mất sạch, đường cong và trục đi qua nhãn bị cắt.
  - **Nay:** khi giấy quanh nhãn có hạt scan, bộ vẽ chỉ xóa nét chữ, cả viền mờ của chữ, rồi vá mỗi chỗ bằng một mảng nền sạch cùng tông lấy ngay cạnh đó. Hạt giấy, chấm lưới, đường cong và đường kẻ được giữ nguyên.
  - **Giữ nguyên cách cũ khi:** nhãn nằm trên giấy trắng (trang số, bảng catalog), người dịch chỉ định `bg_mode`, hoặc không tách được chữ khỏi hình vẽ (chữ dính liền đường cong). Trường hợp cuối vẫn tô như cũ để chữ chắc chắn mất.
  - **Kết quả:** NASA p54: 15/19 nhãn dùng cách xóa mới, `erase_damage` 2 → 0.
- **Xóa nhãn trên bản vẽ không còn cắt đứt đường gióng, đường kích thước và đường dẫn chú thích:** nhãn nằm giữa nét vẽ (chế độ `stroke_mask`) trước đây bị xóa bằng cách tô mọi điểm ảnh cùng màu chữ trong khung. Mọi đường kẻ đen chạy qua nhãn đều đứt một đoạn: đường gióng dọc qua `Adjustable Stroke` (JIS p5), đường dẫn chéo của `Thru.hole` (JIS p13), đường dẫn ở AirTAC p9.
  - **Nay:** nhãn trên bản vẽ cũng được xóa theo từng chữ. Đường thẳng dài hơn mọi chữ và chạy ra ngoài nhãn được tách ra trước. Đường dẫn chéo dính vào chữ được nhận theo đoạn thẳng nó vẽ ngay sát nhãn. Nét màu (đường tâm xanh, đỏ) không bị coi là chữ.
  - Chữ nằm đúng khe giữa hai vùng chữ OCR (OCR tách dòng tại đường gióng) cũng được xóa.
  - Nhãn trong ô bảng giữ cách cũ.
  - **Kết quả:** JIS p5 mục còn mực sót 5 → 3. Đường kẻ qua nhãn liền mạch trên JIS p5, p13, p14 và AirTAC p9.
- **Xóa nhãn chéo không còn xóa nét đứt của đường cong biểu đồ:** ở NASA p79, nét đứt chạy sát nhãn hai dòng `COMPARABLE LIFE / FOR ROTATING BEARINGS` nằm trong dải xóa và có cỡ như một ký tự, nên bị xóa mất một đoạn dài. Nay nét dẹt (dài theo hướng nhãn, mỏng theo chiều ngang nhãn so với chiều cao chữ) được giữ lại; chữ, kể cả dấu gạch nối, vẫn bị xóa. Phát hiện nhờ chỉ số `erase_damage` mới của benchmark.

### Added (benchmark, chỉ dành cho phát triển)
- Chỉ số `erase_residue` (mực chữ Anh còn sót sau khi xóa) và `erase_damage` (bước xóa đổi điểm ảnh ngoài nét chữ: mảng tô phẳng trên nền chấm, xóa nhầm nét bản vẽ), đo trên ảnh sau bước xóa mà renderer ghi khi đặt `LUKA_BENCH_ERASED`.
- `erase_damage` tính viền mờ và nét mảnh của chữ scan là chữ; `erase_residue` không tính chấm nền nhỏ hơn 1/4 dòng chữ nằm trong khung chữ OCR. Cả hai trước đây báo nhầm khi bước xóa làm đúng.
- Kiểm tra `item_style` (góc xoay, cỡ chữ, đậm, số dòng của mục đã vẽ); `layout.json` ghi thêm `bold` và `lines` cho từng mục.
- Mốc dữ liệu `core-r4`: NASA thêm p79 và dịch nhãn dọc/chéo bằng `span_ids`; 6 trang scan quân đội làm trang đối chứng (`rotated_spans` phải bằng 0); chỉ số tham khảo `extra_spans` cho độ chính xác của prepare.

## [0.6.0] - 2026-12-03
### Added
- **Dịch được nhãn chéo trên biểu đồ scan:** trước đây prepare chỉ đọc chữ ngang và chữ xoay 90°/270°, nên nhãn vùng nằm nghiêng theo đường cong biểu đồ (`FAVORABLE LUBRICATION` nghiêng ~40° ở NASA p54, `OSCILLATING BEARING LIFE` nghiêng 75° và nhãn hai dòng `COMPARABLE LIFE / FOR ROTATING BEARINGS` ở NASA p79) bị giữ nguyên tiếng Anh.
  - **Prepare:** lượt chữ dọc nay cũng tìm chuỗi ký tự xếp thẳng hàng theo góc nghiêng 12–78°. Mỗi chuỗi được xoay thẳng rồi OCR như một dòng, chỉ giữ dòng có từ thật và độ tin cậy ≥80. Đường lưới, đường cong và nét gạch của đường đứt cắt qua nhãn được xóa trước khi đọc và đo cỡ chữ, nên chữ chạm đường lưới vẫn đọc đúng và cỡ chữ không bị đo phồng. Nhãn nhiều dòng được tách thành từng dòng. Kết quả là vùng chữ có `rot320`/`rot75` kèm dải xoay `rbox`.
  - **Render:** chỉ xóa các nét cỡ ký tự nằm trong dải nghiêng, đường cong và đường lưới đi qua nhãn giữ nguyên. Chỗ xóa được tô bằng chính hạt giấy scan xung quanh. Bản dịch vẽ nghiêng đúng góc, các nhãn chéo cùng góc trên một trang dùng chung cỡ chữ.
  - **Người dịch:** dịch bằng `span_ids` như vùng chữ thường; nhãn chéo nhiều dòng thì gộp `span_ids` các dòng, bộ vẽ ghép chúng thành một dải nghiêng chung với khoảng cách dòng theo bản gốc.
  - **Kết quả:** bộ `core`: NASA p54 vùng bắt buộc chưa có vùng chữ 3 → 0 (lỗi mở cuối của NASA p54 ở prepare). 0 trang đổi ảnh ở cả ba chế độ đo, không trang nào khác có vùng chữ chéo, prepare không chậm thêm. Ngoài bộ đo: 0 nhãn chéo giả trên 10 trang của 2 tài liệu scan quân đội và 9 trang NASA khác.

## [0.5.1] - 2026-12-03
### Changed
- **Prepare nhanh hơn khi có nhiều trang cần OCR:**
  - **Trước:** prepare dựng xong mọi trang rồi mới bắt đầu OCR, đo kiểu chữ trên một lõi, và chờ cả tài liệu xong lượt đầu mới khởi động lượt OCR thứ hai.
  - **Nay:** việc OCR của mỗi trang được gửi ngay khi trang đó dựng xong. Trang nào có kết quả thì đo kiểu chữ trong lúc các tiến trình con OCR trang khác. Lượt thứ hai của một trang bắt đầu ngay khi lượt đầu của chính trang đó xong.
  - **Kết quả:** đầu ra giống hệt từng byte trên 14 trang JIS. Bộ `core`: JIS 104 → 89 giây, AirTAC 13,5 → 10,9, NASA 14,7 → 13,5. Không chỉ số nào thay đổi.

### Fixed
- **Ký hiệu đường kính trên trang scan không còn bị đọc thành `®`/`©`:** bộ OCR tiếng Anh không có ký tự `Ø`, nên `Thru.hole:Ø5.2` bị đọc thành `Thru.hole:®5.2` và `Ø32~Ø100` thành `®32~d100`; ký hiệu sai lọt sang bản dịch. Prepare nay đổi `®`/`©` đứng trước số hoặc mã kích thước (`ØCD`, `8-ØJ`) thành `Ø`, và sửa đầu trên của khoảng đường kính khi `Ø` bị đọc thành `0`/`d`/`%`/`»`, hoặc thành `9` nếu số đọc ra vô lý (`Ø32~9100` → `Ø32~Ø100`). Ký hiệu bản quyền (`© Festo`, `©2020`) và nhãn hiệu (`FESTO®`) giữ nguyên. Bộ `core`: 67 vùng chữ JIS và 3 vùng AirTAC p9 được sửa.
- **Số khoanh tròn dính đầu nhãn được tách riêng và giữ nguyên ảnh gốc:** OCR đọc `①Model`, `④Magnet` thành `®Model`, `@®Magnet`, nên người dịch phải nhìn ảnh để đoán số, còn bộ vẽ xóa số gốc rồi vẽ lại. Prepare nay cắt riêng phần số tại khe trắng ngay sau vòng tròn. Chỉ cắt khi glyph đầu rộng xấp xỉ bằng chiều cao, tức đúng là một vòng tròn, và luôn chỉ cắt một vòng, kể cả khi OCR trả về hai ký hiệu. Phần số thành vùng chữ mã (`keep_ink`) mà bộ vẽ luôn giữ; nhãn chỉ còn chữ để dịch. Bộ `core`: JIS cắt 25/26 nhãn số khoanh tròn (nhãn còn lại có khung OCR chỉ bắt được nửa vòng, giữ như cũ). Nhãn `③Stroke` ở JIS p2, trước đây chưa dịch được, nay nhận quy tắc lặp. Vùng chữ chạy qua đường kẻ bảng giảm từ 198 xuống 195.

## [0.5.0] - 2026-12-03
### Fixed
- **Dòng chữ gốc chạy qua đường kẻ bảng được tách theo ô:** một số PDF ghi chữ của hai ô liền nhau thành một dòng (`size(mm) size(mm)` ở AirTAC p3), nên bản dịch bị vẽ đè qua đường kẻ. Prepare nay tách dòng tại đường kẻ dọc khi đường kẻ đi qua khe giữa hai ký tự và có mực đậm suốt chiều cao dòng. Đường phân cách trắng hoặc vô hình mà PDF cũng chứa không bao giờ làm tách dòng. Bộ `core`: AirTAC p3 vùng bắt buộc bị mất chữ 1 → 0 (sửa lỗi mở cuối của AirTAC), Misumi p2 tách 3 tiêu đề khỏi nhãn đóng khung `Table 1`/`Table 2`; 0 dòng bị tách trên 18 trang `native` và 22 trang JHF.
- **Trang scan có thêm một lượt OCR thứ hai cho phần chữ lượt đầu bỏ sót:** lượt OCR trang hay bỏ qua chữ nằm sát đường kích thước hoặc chú thích đè lên biểu đồ. Sau lượt đầu (và lượt chữ dọc), mọi vùng chữ đã đọc được che trắng, phần còn lại được OCR một lần nữa với cùng bộ lọc như bước đọc chữ ngoài lớp chữ (dòng có từ thật, độ tin cậy ≥80, đọc lại ở 2x quanh nhãn). Vùng chữ rác nằm dưới chữ mới đọc được bị bỏ; vùng chữ đã đọc đúng thì giữ. Bộ `core`: vùng bắt buộc bị mất chữ 12 → 10 (AirTAC p9 `C+Stroke`, JIS p13 `Aluminum alloy`), vùng chưa được dịch phủ 15 → 14 (`C+Stroke` nhận quy tắc lặp có sẵn). Không vùng thừa nào trên 14 trang JIS và 5 trang danh mục phụ tùng scan; NASA p56/p59 đọc thêm chú thích biểu đồ (`DIESTER OIL (SYNTHETIC)`, `AIR-OIL MIST`). Chi phí khoảng 1 giây mỗi trang scan.
- **Quy tắc lặp (`repeat`) chịu được một ký tự bị OCR đọc nhầm:** nhãn dài (≥4 chữ cái) vẫn khớp khi OCR nhầm 1 ký tự quen thuộc (2 ký tự nếu nhãn ≥14 ký tự): `S`→`5`/`8`/`$`, `O`→`0`, `B`→`8`, `l`/`I`→`1`, `+`↔`t`… Ví dụ `AB+8troke` và `AtStroke` nay nhận quy tắc `AB+Stroke`, `A+Stroke`. Nhãn ngắn (`MS` với `M5`) không bao giờ khớp kiểu này. Bộ `core`: vùng bắt buộc chưa được dịch phủ 17 → 15 (JIS p7, p12); bộ `native` và `jis` không đổi điểm ảnh nào.
- **Đọc được chữ CAD vẽ bằng nét vector và chữ trong hình trên trang chữ gốc:**
  - Bản vẽ CAD xuất sang PDF thường vẽ nhãn bằng nét vector, còn catalog hay dán chữ dưới dạng hình. Lớp chữ gốc không có những chữ này nên trước đây chúng không thành vùng chữ, và AI dịch phải tự thấy rồi vẽ khung thủ công.
  - Nay trên trang chữ gốc (không phải scan), prepare che toàn bộ chữ gốc trên ảnh trang rồi OCR phần còn lại một lần (Tesseract `--psm 11`). Chỉ giữ dòng có độ tin cậy ≥80 và có từ thật (≥3 chữ cái, có nguyên âm), rồi ghép các mảnh cùng dòng nằm sát nhau (`LOCATION` + `OF`, `C` + `BOLT`). Nhờ vậy mã kích thước, nét gạch và đường cong đọc nhầm thành chữ không thành vùng chữ.
  - Bộ `core`: vùng bắt buộc mà prepare không đọc được chữ 30 → 14 ở lượt OCR đầu (JHF p42 18 → 2), không kiểm tra nào hồi quy, ảnh render của bản dịch đóng băng không đổi điểm ảnh nào. Dịch thử JHF p42 bằng `span_ids` của các vùng mới: chữ CAD cũ được xóa sạch, nét bản vẽ còn nguyên.
  - Trên 20 trang JHF (p30–49) tìm thêm nhãn CAD thật ở 7 trang (`POSITION 3 FULLY RETRACTED`, `AIR IN`, `SQUARE`…). Trên 18 trang của bộ `native`, phần thêm vào chỉ là logo (`FESTO`, `BUCHER`), nhãn biểu đồ thật (`at 140 bar`) và 1 vùng rác.
  - Chi phí: khoảng 0,7 giây mỗi trang chữ gốc (20 trang JHF: 9 → 23 giây).
  - Chữ CAD nhỏ hay mất mảnh khi OCR ở cỡ trang (`OPTION`, dấu `+`, chữ `HOLES` của `R HOLES`). Khi trang có nhãn, vùng quanh mọi nhãn được ghép thành một ảnh, phóng to 2 lần và OCR lại một lần. Ở mỗi chỗ giữ bản đọc tin cậy hơn và dài hơn; chữ bị mép vùng cắt thì giữ bản đọc cỡ trang. Các nhãn liền nhau trên một dòng được ghép lại (`MOUNTING HOLES`, `PIVOT PIN`). Bộ `core`: 14 → 12 (JHF p42 2 → 1, JHF p9 1 → 0); 21 trang JHF chậm thêm khoảng 2 giây.
- **Đọc được nhãn chữ dọc trên trang scan:**
  - Trước đây chỉ OCR theo dòng ngang. Nhãn trục biểu đồ, chú thích chạy dọc mép hình và chữ dọc trên bản vẽ bị bỏ sót, hoặc lớp OCR cũ của bản scan đọc thành rác (`v Z`, `CcE4`).
  - "Trang scan" gồm trang được OCR, và trang có lớp chữ ẩn phủ trên ảnh scan. Trên các trang này, công cụ đọc chữ dọc theo ba bước:
    - Bộ phát hiện chữ dọc bằng xử lý ảnh (khoảng 0,3 giây/trang) tìm nét chữ xếp thành vệt dọc dài mà vệt ngang ngắn. Cột số trong bảng bị loại vì giữa các hàng có dòng trống.
    - Các vùng ứng viên, xoay đứng, được ghép thành một ảnh và OCR một lần cho mỗi chiều xoay (90° là chữ đọc từ dưới lên, 270° là chữ đọc từ trên xuống).
    - Chỉ chiều xoay nào đọc ra từ thật mới OCR lại cả trang xoay để đọc chính xác. Trang không có chữ dọc chỉ tốn bước rẻ.
  - Chỉ giữ dòng có độ tin cậy ≥80 và có từ thật. Chữ ngang của trang mà Tesseract tự xoay về bị loại theo từng từ.
  - Vùng chữ rác nằm dưới nhãn dọc mới được bỏ; vùng chữ đã đọc đúng thì giữ nguyên.
  - Khi dịch nhãn dọc lấy từ OCR, khung được nới theo bề ngang dòng (tối đa 30% bề dày) như khung của chữ gốc trong PDF, vì khung OCR chỉ ôm sát chữ in hoa. Trên nền scan lấm tấm, chỉ mực đậm mới chặn việc nới. Nhờ vậy chữ tiếng Việt có dấu không bị co nhỏ: trên NASA p54, cỡ chữ nhãn trục tăng từ 28–35px lên 43–55px, bằng chữ gốc.
  - Bộ `core`: vùng bắt buộc mà prepare không đọc được chữ 37 → 30, không kiểm tra nào hồi quy. Prepare JIS 72 → 81 giây; tài liệu không có chữ dọc gần như không chậm thêm, trang biểu đồ có nhãn dọc thêm khoảng 4–7 giây.
  - Ví dụ: NASA p54 đọc được đủ các nhãn trục và vùng chú thích dọc (`BEARING SPEED FACTOR…`, `REGION OF POSSIBLE SURFACE DISTRESS WITH BULK SLIDING`), chỉ còn sót 3 nhãn chéo khoảng 40°; JIS p11 đọc thêm nhãn trục `Allowable lateral load…` và `Load mass(kg)`.

### Changed
- **Bước OCR chữ ngoài lớp chữ nhanh hơn:** bỏ lượt Tesseract thử lại chữ đảo màu (chữ sáng trên nền tối nằm ở banner chữ gốc, đã được che), ảnh tạm lưu với mức nén thấp; mỗi lần gọi Tesseract nhanh hơn khoảng 17%, kết quả giống hệt.
- **Bộ đo benchmark (dành cho phát triển):** chế độ `run` (chỉ render) không chấm các kiểm tra theo chỉ số prepare nữa, vì nó đọc vùng chữ đóng băng; các kiểm tra đó do `--prepare` và `--e2e` chấm. Kiểm tra trong `dev/bench_expectations.json` nhận thêm trường `modes` để chỉ chấm ở một số chế độ.
- Bộ `core` từ v0.4.0 đến v0.5.0: vùng bắt buộc mà prepare không đọc được chữ 37 → 9, vùng bắt buộc chưa được bản dịch phủ 17 → 14 (`--e2e`), không kiểm tra nào hồi quy; 5 lỗi mở đã sửa.

## [0.4.0] - 2026-12-03
### Changed
- **Bộ đo benchmark mới `dev/bench.py` (dành cho phát triển), thay `dev/layout_metrics.py`:**
  - `run` đo một phiên bản mã (cây làm việc hoặc một commit qua worktree tạm) trên dữ liệu vào đóng băng, theo 4 tầng:
    - prepare: vùng chữ bị đường kẻ cắt qua, vùng chứa `|`, nhiễu, độ tin cậy OCR;
    - render: kiểu chữ, cảnh báo theo mục, số vùng chữ chưa dịch, điểm ảnh bị đổi ngoài khung dịch;
    - lớp chữ PDF;
    - công sức dịch.
  - `compare` từ chối so hai lần chạy khác dữ liệu vào. Nó báo tốt lên/xấu đi theo từng trang có ngưỡng nhiễu, và xuất ảnh ghép trước/sau cho mọi vùng ảnh thay đổi.
  - Kiểm tra đạt/không đạt nằm trong `dev/bench_expectations.json`.
  - Quy trình bắt buộc khi sửa `tools\src\` ghi trong `dev/BENCHMARKS.md`.
- **Đổi mốc benchmark (dành cho phát triển):**
  - Bộ chính mới là `core`: 23 trang khó, dịch đầy đủ, gồm 14 trang JIS cùng 9 trang AirTAC, Misumi, HIWIN, Mindman, NASA, JHF. Các trang này có chữ là đường cong vector, bảng nhiều tầng, scan có lớp OCR cũ và nhãn xoay.
  - Bộ phụ `native` (14 trang PDF chữ gốc) thay bộ `multi`.
  - Mốc mới: `core_690842b` và `native_690842b`, kèm cặp so với v0.3.0.
  - Kiểm tra đạt/không đạt nhận mẫu trang (`jis/*`).
- **Đáp án cho bộ `core` (dành cho phát triển):**
  - 1235 vùng bắt buộc phải dịch trên 23 trang, có cả chữ mà công cụ bỏ sót hoàn toàn.
  - Hai chỉ số mới: `required_unspanned` (prepare đọc được chữ của vùng hay không) và `required_uncovered` (chữ tiếng Anh còn nguyên trên ảnh).
  - Kiểm tra `xfail` cho 12 lỗi đang mở; sửa được lỗi nào thì báo XPASS.
  - Lệnh `seed-required` dùng để lập đáp án khi thêm trang.
  - Mốc mới: `core-r2_5b93e28`.
- **Đo trọn đường đi cho thay đổi ở prepare, và đo thời gian (dành cho phát triển):**
  - `run --e2e` prepare lại PDF gốc, ánh xạ bản dịch đóng băng sang vùng chữ mới, rồi dựng ảnh như thường. Prepare không đổi thì bản dịch ánh xạ ra y hệt (đã kiểm trên 23 trang).
  - Hai chỉ số mới: `remap_lost` (mục không còn vùng chữ để gắn) và `remap_changed` (vùng chữ mới đọc khác chữ cũ).
  - Mỗi lần chạy ghi thời gian prepare/render/build-pdf theo tài liệu. `compare` báo `SLOWER` khi chậm hơn 1,5 lần và hơn 5 giây trên cùng máy.
  - Mốc mới: `core-r2_5f1400e`, `core-r2_5f1400e_e2e`, `core-r2_dd6b5f1_e2e`.
- **Đáp án `r3` (dành cho phát triển):** 36 vùng đáp án JIS được siết từ khung cả vùng chữ về khung của riêng nhãn (`Thru.hole` trong `M4x0.7 Thru.hole:Φ3.4`). `required_unspanned` tính cả vùng chữ chứa vùng đáp án. Kiểm tra `item_min_size` chỉ nhận mục cách điểm `near` tối đa 40px. Mốc mới: `core-r3_c1a82bc`, `core-r3_dd6b5f1`, `core-r3_c1a82bc_prep`.

### Fixed
- **Quy tắc `repeat` dịch được nhãn nằm giữa mã và số, và chịu được lỗi OCR nhẹ:**
  - Nhãn nằm trong một vùng chữ dài như `M4x0.7 Thru.hole:Φ3.4` hay `Stroke≤100` nay được dịch. Công cụ cắt vùng chữ thành phần trước / nhãn / phần sau tại khe trắng giữa các ký tự trên ảnh, nên chỉ phần nhãn bị xóa và vẽ lại; mã và số giữ nguyên điểm ảnh gốc và vẫn nằm trong lớp chữ tìm kiếm.
  - Công cụ chỉ cắt khi an toàn: phần còn lại không có từ tiếng Anh khác (không dịch nửa vời `F+Stroke+Adjustable`), nhãn ngăn với mã bằng dấu cách hoặc dấu phân cách, số nét trong phần xóa không vượt số ký tự của khóa (OCR đọc thiếu `Φ` hay chữ số thì bỏ qua), và chỗ trống đủ cho bản dịch.
  - Khóa khớp cả khi OCR thiếu/thừa dấu cách hoặc mất dấu chấm (`CB: CBtype`, `Thruhole`); khớp chính xác luôn được thử trước. Khóa một dòng khớp cả các vùng chữ liền nhau trên một dòng (`Without` + `magnet`).
  - Bộ `core` (đáp án `r3`): vùng chữ tiếng Anh còn trên ảnh 55 → 17, vùng chữ chưa dịch 43 → 31; không chỉ số nào xấu đi, bộ `native` không đổi điểm ảnh nào.
- **Vùng chữ OCR không còn gộp qua đường kẻ bảng:** Tesseract đọc đường kẻ dọc cắt ngang dòng chữ thành `|` (thường rộng 11px, vượt ngưỡng lọc cũ 10px, và trên trang scan không có đường kẻ vector nào). Nay mọi token chỉ gồm `|` được coi là một đường kẻ ảo, và từ có `|` dính liền (`sizeltem|`, `|30.5|3.5/29|`) được cắt tại từng dấu `|`. Trên OCR thô 6 trang catalog JIS đã hết các vùng gộp kiểu `acting | Pull`, `A | AB | AC`, `St<50 | St=75`. Prepare lại cả 14 trang JIS: vùng chữ chứa `|` 56 → 0, ký tự `|` lọt vào lớp chữ PDF 20 → 0, mục `box` thủ công 18 → 16, và tiêu đề bảng trước bị bỏ sót (`Bore size\Item`) nay được quy tắc `repeat` dịch tự động.
- **Nhãn kích thước CAD và nhãn đơn dòng ngắn không còn tự xuống dòng hay co quá nhỏ:**
  - Nhãn ≤32 ký tự, nguồn nằm trên một dòng, không ở trong ô bảng thì không tự ngắt dòng.
  - Khi mở rộng khung theo nhu cầu, công cụ bỏ qua viền khử răng cưa mờ của chính nét chữ gốc (2px sát mép hộp OCR); trước đây viền này chặn việc mở rộng ngay tại chỗ.
  - Nếu vẫn phải co dưới `min_size` hoặc bị tràn, chữ font hẹp được nén ngang tối đa còn 80% trước khi giảm cỡ (`hscale` ghi trong `page_XXXX_layout.json`).
  - Đo trên catalog JIS: `TINY_FONT` 7 → 2, `OVERFLOW` 1 → 0. Bộ 19 trang thử không đổi chỉ số.

## [0.3.0] - 2026-12-02
### Added
- **Benchmark hồi quy theo phiên bản (dành cho phát triển):** `dev/BENCHMARKS.md` là mục lục bộ benchmark (19 trang thử + catalog AirTAC ACQ 14 trang, lưu ở `no-upload-dev\bench\`), kèm bảng kết quả theo commit và số liệu tóm tắt trong `dev/benchmarks/`.
- **Ánh xạ lặp (`repeat`) cho nhãn xuất hiện nhiều lần:** `repeat_rules.py` (mới) cho phép khai báo một lần `{"chữ gốc": "bản dịch"}` trong tệp trang (khóa `repeat`) hoặc dùng chung nhiều trang trong `work\repeat.json`; công cụ tự sinh mục dịch cho mọi vùng chữ khớp mà không mục `items` nào nhận. Khóa nhiều dòng khớp các dòng xếp chồng trong cùng một ô; giá trị là chuỗi hoặc đối tượng có `text` cùng các thuộc tính mục (`bold`, `align`, `size`...). Mục tường minh luôn thắng; quy tắc dài thử trước; lỗi khai báo báo `INVALID_REPEAT`. Thử trên SureServo trang 15: 20 quy tắc thay cho 49 mục viết tay, ảnh render trùng khớp từng điểm ảnh. `work\repeat.json` cũng được dọn cùng các tệp theo tài liệu khi chuẩn bị một PDF khác, tránh rò quy tắc của tài liệu trước.
- **`UNTRANSLATED_HINT`:** sau khi render, mỗi trang có cảnh báo liệt kê các vùng chữ gốc chưa dịch nhưng còn từ tiếng Anh thật (từ ≥3 chữ cái có chữ thường, không phải mã/số liệu/URL; OCR phải đạt độ tin cậy ≥70). Giúp phát hiện nhãn bị bỏ sót.
- `span_quality.py` (mới): bộ lọc chất lượng vùng chữ nguồn dùng chung cho lớp chữ ẩn và cảnh báo.

- `dev/layout_metrics.py` (mới, dành cho phát triển): chạy lại render cho các thư mục `work\` thử nghiệm và ghi chỉ số kiểu chữ (số mục co nhỏ, độ chênh cỡ chữ trong cùng nhóm, nhóm trộn font thường/hẹp, số cảnh báo theo loại) cùng bản sao ảnh xem trước để so sánh trước/sau khi sửa công cụ.

- **`paragraph` và `justify` cho đoạn văn xuôi:** mục dịch đặt `"paragraph": true` thì công cụ bỏ qua các `\n` do người dịch gõ, tự ngắt dòng theo bề rộng khung (hai `\n` liên tiếp = ngắt đoạn) và cứu dòng cuối chỉ còn một từ bằng cách thu hẹp chiều rộng ngắt tối đa 15% mà không thêm dòng. `"justify": true` còn giãn các dòng giữa đoạn khớp mép phải (chỉ khi dòng đã đầy ≥72% khung và mỗi khoảng trắng giãn tối đa 2,2 lần); dòng cuối đoạn giữ nguyên. Không bật thì hành vi cũ không đổi. Mục `paragraph` không tham gia khóa cỡ chữ theo nhóm.

### Changed
- **`GROUP_SPREAD` bắt thêm các nhãn xếp một hàng nhưng cách xa nhau** (hai vùng chữ cùng hàng cách nhau ≥150px và ≥8 lần chiều cao dòng), vốn lọt qua kiểm tra diện tích vì hộp bao rất mỏng; gộp kiểu này từng xóa dải ngang qua nhiều hình.
- **Chữ trong nhãn đơn dòng không còn co nhỏ khi bên cạnh còn chỗ trống:** khi bản dịch phải thu nhỏ, đổi sang font hẹp hoặc tràn, công cụ mở rộng khung sang ngang (tối đa 700px ở 250 DPI) vào vùng nền thật sự trống rồi mới chọn cỡ chữ; dừng trước nét ảnh, đường kẻ và vùng chữ lân cận. Không áp dụng cho ô bảng và chữ nhiều dòng.
- **Cỡ chữ và font đồng đều hơn trong cùng cột/danh sách:** việc khóa chung `(font, cỡ chữ)` cho các mục anh em nay áp dụng cả với mục đặt `size` trong JSON (xem `size` là mức trần chung) và cho các nhãn đơn dòng xếp thành một cột (cùng mép, cùng cỡ gốc). Bỏ qua nhóm nếu cỡ chung thấp hơn `min_size` của một thành viên, tránh sinh `TINY_FONT`.
  - Đo trên 19 trang thử: mục co nhỏ dưới 80% cỡ gốc giảm 8 → 2, độ chênh cỡ chữ trong nhóm 0.119 → 0.073, nhóm trộn font 20 → 13, `TINY_FONT` 5 → 0.
- **Lớp chữ ẩn sạch hơn:** không còn ghi lại chữ rác OCR trên hình vẽ (độ tin cậy thấp, quá ngắn hoặc ít chữ-số) và các vùng chữ trùng lặp chồng đúng vị trí; số liệu/kích thước nhiều chữ số vẫn được giữ.
- **`BOX_COLLISION` chỉ báo khi chữ dịch thật sự chồng nhau** (≥20% diện tích của khung nhỏ hơn, tính theo vùng chữ đã vẽ) thay vì theo IoU của khung xóa mở rộng, vốn báo giả cho các dòng xếp liền nhau.
- **Không tô phẳng đè lên hình:** khi chế độ nền `auto` chọn tô phẳng nhưng vùng ngoài các vùng chữ của mục có nét ảnh/hình vẽ (≥3% điểm ảnh khác màu nền), công cụ tự chuyển sang `stroke_mask` (chỉ xóa nét có màu chữ).

- **Lớp chữ ẩn không còn ký tự rỗng/rác khi sao chép hoặc tìm kiếm:**
  - `pdf_builder.py`: ký tự điều khiển và ký tự mà font lớp ẩn (Noto Sans) không mã hóa được (ký hiệu Wingdings/Symbol ở vùng private-use như gạch đầu dòng ``) trước đây thành NUL (`\x00`) khi trích chữ; nay thay bằng khoảng trắng (`－`→`-`, `・`→`·`, `≥`→`>=`, `≤`→`<=`).
  - `prepare_engine.py`: chữ trích từ PDF điện tử loại bỏ ký tự điều khiển (dấu thin-space) ngay từ đầu, nên `ai.txt` và cảnh báo không còn chứa `\x03`.
  - `span_quality.py`: bộ lọc chữ rác OCR chặt hơn — bỏ dấu câu trơ (`|`, `{`, `/ |`), ký tự thay thế `�`, 1–3 chữ cái đơn lẻ (độ tin cậy <90 hoặc hộp quá cao-hẹp/quá to), mảnh toàn từ ngắn có độ tin cậy <75 (`of yd`) và chữ số đơn lẻ có độ tin cậy <70. Số chú thích, từ thật (`FIGURE`, `ALTERNATOR`) vẫn giữ. Trên trang scan sổ tay quân sự, lớp chữ ẩn từ 64 → 39 vùng chỉ còn số chú thích và tham chiếu.

- **Chữ rác OCR và ký hiệu font biểu tượng không còn làm nhiễu `ai.txt`:** vùng chữ OCR bị bộ lọc `span_quality` coi là rác được ẩn khỏi `page_XXXX_ai.txt` và `document_overview.txt` (tiêu đề ghi thêm `N OCR noise omitted`; tệp `spans.json` vẫn đủ). Vùng chữ lấy từ font biểu tượng (Symbol, Wingdings, Zapf Dingbats, `MetaSond` của Festo — số trong khung, mũi tên) được đánh dấu `style.symbol` và xếp vào nhóm số/mã bị lược khỏi bản xem gọn, không còn xuất hiện như `aC`, `aJ`.

- **`GROUP_SPREAD` không còn báo giả cho một dòng chữ bị OCR cắt thành nhiều mảnh:** kiểm tra khoảng cách cùng hàng nay chỉ xét khoảng trống giữa hai vùng chữ liền kề nhau trên hàng (trước đây so mọi cặp nên một câu dài chia thành 5 mảnh sát nhau vẫn bị coi là rải rác). Phát hiện khi dịch lại catalog 14 trang làm mốc so sánh.

### Fixed
- **Trang có thuộc tính `/Rotate` (catalog khổ ngang, trang in ghép đôi) không còn bị đặt chữ và xóa nền sai chỗ:**
  - `prepare_engine.py` / `layout_barriers.py`: PyMuPDF trả tọa độ chữ và nét vẽ theo hệ chưa xoay trong khi ảnh trang đã xoay, nên khung chữ nằm ngoài ảnh (`OUT_OF_BOUNDS`) và công cụ xóa nhầm chữ gốc. Nay mọi khung chữ, hướng chữ (`rotate`) và đường kẻ bảng được quy về hệ hiển thị bằng `page.rotation_matrix`.
  - **Lưu ý:** trên trang xoay, mã `S...` và tọa độ được đánh lại; các tệp `work\translations\page_XXXX.json` viết trước bản vá này cho trang xoay phải được lập lại sau khi chạy `prepare`.
  - `tests/test_rotated_pages.py` (mới): khung chữ phủ đúng mực chữ và đường kẻ nằm đúng nét vẽ ở cả 4 góc xoay.
- **Nhóm `span_ids` rải rác không còn xóa luôn hình vẽ ở giữa:** `render_engine.py` báo `ERROR ... (GROUP_SPREAD)` và bỏ qua mục khi hộp bao của nhóm lớn hơn 6 lần tổng diện tích các vùng chữ (ví dụ gộp cùng một nhãn của ba hình khác nhau). Đặt `"allow_spread": true` nếu thật sự muốn gộp.
- **Mục `box` thủ công nay "nhận" các vùng chữ gốc mà nó che phủ (từ 50% diện tích):** vùng đó không còn bị coi là vật cản khi mở rộng khung và không còn bị ghi lại thành chữ gốc trùng trong lớp chữ ẩn của PDF.

## [0.2.2] - 2026-12-01
### Added
- **Giấy phép rõ ràng:** mã nguồn gốc phát hành theo MIT (`LICENSE`).
  - `THIRD_PARTY_LICENSES.md` viết lại đầy đủ cho cả ba nhóm thành phần đóng gói:
    - công cụ thực thi: PyMuPDF AGPL-3.0, Python, Pillow, NumPy, OpenSSL, PyInstaller, VC++ Runtime;
    - bộ Tesseract cùng toàn bộ DLL đi kèm (JBIG-KIT GPL-2.0, libiconv LGPL-2.1, GCC runtime);
    - phông Noto (OFL-1.1) và DejaVu.
  - Thư mục `licenses/` chứa toàn văn các giấy phép.
  - Mục giấy phép trong `README.md`; gói Release đóng kèm `LICENSE` và `licenses/`.

### Fixed
- **Không còn trộn trang của tài liệu cũ vào PDF mới khi `work\` sót lại từ lần chạy dở:**
  - `prepare_engine.py`: ghi dấu vân tay `source_sha256` của PDF nguồn vào `manifest.json`; khi `prepare` một PDF khác (khác đường dẫn hoặc khác nội dung), tự xóa các tệp cũ trong `pages\`, `previews\`, `translations\`, `rendered\`, `rendered_previews\` cùng `manifest.json`, `document_overview.txt`, `glossary.md` (từ chối symlink/junction) và in `Cleared <N> stale file(s) from a previous document -> ...`. Chuẩn bị bổ sung từng cụm trang của cùng PDF vẫn giữ nguyên tiến độ.
  - `render_engine.py` đóng dấu `source_sha256` vào `page_XXXX_layout.json`; `pdf_builder.py` bỏ qua ảnh render không khớp nguồn (giữ trang gốc, cảnh báo `WARNING: page <p> rendered image does not match the source PDF`).
  - `tests/test_pdf_builder.py`: 2 bài kiểm thử hồi quy (prepare → render → prepare PDF khác → build; prepare bổ sung cùng PDF và từ chối layout lạ).
- **Kiểu chữ OCR (cỡ, đậm, màu) nhất quán cho PDF scan:** trước đây mỗi khung chữ được đoán độc lập từ hình chữ nhật OCR, nên thân bài cùng một kiểu bị gán cỡ 20–49px và chữ đậm bật/tắt theo hình dạng từ (`may`, `cause` bị coi là đậm).
  - `ocr_style.py` (mới):
    - Đo **theo từng từ**: chiều cao mực thật lấy dải mực chính quanh khung từ. Dải này nhặt lại chấm chữ `i` bị Tesseract cắt, đồng thời loại đường kẻ bảng ngang/dọc và dòng bên cạnh bị dính vào khung.
    - Xét **chữ đậm bằng độ dày nét** (`2 × diện tích mực / chu vi mực`, chia cho cỡ chữ) so với mức chữ thường chung của các trang được chuẩn bị, thay cho tỷ lệ điểm ảnh tối.
    - **Gom cỡ chữ theo cấp** trên mỗi trang (cấp nhiều chữ nhất, thường là thân bài, nhận thành viên trước).
    - **Màu chữ** lấy từ lõi nét, không lẫn viền khử răng cưa.
  - `ocr_parser.py`: khung chữ mang theo hộp từng từ (chỉ dùng nội bộ, không ghi vào `page_XXXX_spans.json`).
  - `render_engine.py`: mục dịch gồm nhiều khung chữ lấy đậm/màu theo đa số ký tự và cỡ theo trung vị có trọng số ký tự, thay vì theo khung dài nhất.
  - Trên catalog 14 trang mẫu: số cỡ chữ khác nhau mỗi trang giảm từ 10–24 xuống 6–10; 64–88% khung chữ thuộc cùng một cỡ thân bài.
  - `tests/test_ocr_style.py`: 5 bài kiểm thử trên trang tổng hợp.

## [0.2.1] - 2026-11-30
### Improved (5 nguyên lý tổng quát về nền, quang học NotoSans & đồng bộ kiểu chữ)
- `render_engine.py`:
  - **Tái tạo nền tổng quát (`gradient_h` + chống gradient giả trên viền bảng):** hỗ trợ đầy đủ chuyển sắc ngang (kèm nội suy theo cột từ dải sạch trên/dưới cho banner nhiều điểm dừng), giới hạn vòng lấy mẫu nằm trong vách ô bảng `clip_bounds`, đồng thuận đa cạnh loại cạnh ngoại lai và kiểm tra tương quan chéo để không bao giờ tô xám loang trong ô bảng trắng.
  - **Định vị quang học chuẩn `NotoSans` (`cap_metrics` / `line_ink_vbounds`):** bù chính xác khoảng rỗng đầu dòng `cap_top = 35%` của `NotoSans` cho cả căn giữa hộp (`valign="middle"`, hết hẳn hiện tượng chữ tụt đáy hộp) lẫn căn đỉnh (`valign="top"`, tự động kích hoạt cho văn xuôi nhiều dòng căn trái và neo về đúng dòng đầu `base_box[1]` để thẳng hàng số thứ tự gốc, kế thừa bước dòng gốc từ `span_ids`).
  - **Hiệu chuẩn `_layout_fit` theo chiều cao mực FreeType thực & chuyển `NotoSans-Condensed` sớm:** loại bỏ trần ép nhỏ dòng đơn, giữ trọn chiều cao chữ hoa tương đương bản gốc.
  - **Pass 2 Đồng bộ kiểu chữ toàn trang (`_harmonize_sibling_groups`):** tự động khóa chung 1 cỡ chữ và 1 họ font (`normal`/`condensed`) cho các mục cùng cấp thiết kế (danh sách gạch đầu dòng, cột bảng lặp lại, hộp nhãn pill).
  - **Khớp ô bảng chính xác hơn:** lề trong ô `+2/-2` (xóa sạch chữ sát vách như nét `P` mà giữ nguyên viền) và nới 1px viền khử răng cưa ngoài rào chắn.
- `prepare_engine.py`: ước lượng `size_px` cho trang OCR theo lớp ký tự TrueType (`cap+desc: /0,95`, `cap-only: /0,74`, `x-height: /0,56`) để các dòng có và không có nét đuôi (`g, j, p, q, y`) cho cùng cỡ chữ đồng nhất.
- `layout_barriers.py`: đổi `_pixel_barrier_limit` sang khoảng cách màu **RGB** (dừng chuẩn tại viền hộp xám nhạt trên nền màu); mở rộng `detect_table_cells_around` hỗ trợ ô bảng hở mép ngoài (không kẻ viền dọc 2 biên) và chặn vách dọc nhảy sang bảng kế bên qua khe hở.
- `tests/test_render_engine.py`: bổ sung 6 bài kiểm thử hồi quy khóa chặt cả 5 nguyên lý (`38/38` Python `unittest` PASS).

## [0.2.0] - 2026-11-30
### Added & Improved
- **Toàn cảnh tài liệu & Nhất quán thuật ngữ (`work\document_overview.txt` + `work\glossary.md`):**
  - `prepare_engine.py` & `cli.py`: xuất thêm tệp văn bản tiếng Anh sạch, không tọa độ `work\document_overview.txt` (có tự nhận diện thứ tự đọc 2 cột và lọc nhiễu số/OCR) và in dòng `Wrote overview -> ...`.
  - `SKILL.md`: bổ sung **Bước 1b** yêu cầu Agent đọc `work\document_overview.txt` và chốt bảng thuật ngữ & văn phong `work\glossary.md` trước khi dịch cụm trang đầu tiên.
- **Góc nhìn gọn cho AI (`work\pages\page_XXXX_ai.txt`, giảm ~20× dung lượng / token đầu vào):**
  - `prepare_engine.py`: xuất tệp rút gọn 1 dòng/span `page_XXXX_ai.txt` bỏ vỏ JSON và các ô số liệu/mã có chữ số, **giữ nguyên 100% mã ID gốc `S...`** (không đánh số lại) và giữ nguyên vẹn `page_XXXX_spans.json` cho `render_engine.py` tra tọa độ chuẩn tới 0 pixel; luôn giữ lại các từ thuần chữ cái IN HOA (như `TOTAL`, `PRICE`, `SCOPE`) để không ẩn nhầm tiêu đề.
- **Nâng cấp sâu chất lượng dịch thuật (`si_visual_translation.md`):**
  - Kế thừa bộ chuẩn ngữ nghĩa & văn phong từ `luka-loop` (ưu tiên chính xác ý nghĩa & tiếng Việt tự nhiên, tư duy 2 pha dịch trọn câu/đoạn trước khi gom `span_ids`, tái cấu trúc cú pháp có kiểm soát, giữ thang mức khẳng định/nhân quả/rào đón/biên logic, xử lý câu vắt trang, khử gạch nối cuối dòng và ví dụ đối chiếu *few-shot*).
- `AGENTS.md`, `.agents/adapters/{antigravity,claude-code}.md`, `tests/test_cli.py`: cập nhật quy tắc an toàn prompt-injection cho các tệp mới, ánh xạ công cụ và bổ sung bài kiểm thử hồi quy (`32/32` Python `unittest` PASS).

## [0.1.1] - 2026-11-29
### Fixed & Improved
- `ocr_parser.py`: dùng `csv.QUOTE_NONE` khi đọc Tesseract TSV để không bị nuốt hàng trăm span khi văn bản có dấu ngoặc kép `"` (ví dụ cỡ ren `1/8"`, `1/4"`); mở rộng bộ nhận diện mã linh kiện/ren (`Rc1/8`, `F-ACQ12LB`, `CMSG`, `SPCC`) và ký tự đơn lẻ.
- `prepare_engine.py`, `ocr_parser.py`, `prepare_pdf.ps1`, `cli.py`, `SKILL.md`: đặt `OMP_THREAD_LIMIT=1` khi chạy Tesseract đa luồng tránh tranh chấp luồng OpenMP, nâng timeout OCR mặc định lên `45s` và thêm cơ chế tự thử lại tuần tự 1 lần khi timeout.
- `layout_barriers.py`: trích thêm đường chéo chia ô tiêu đề bảng (`diag_lines`), lọc nét chữ vector `[`/`]`/`I`/`l` (theo chiều dài `>= 24px` và tỷ lệ cạnh `>= 8:1`) không bị nhận nhầm làm đường viền dọc bảng, và thêm `trim_box_to_edge_barriers` cắt lẹm khung OCR chạm vào đường gạch chân tiêu đề.
- `render_engine.py`: hỗ trợ ô tiêu đề chia chéo, bảo vệ nét vẽ CAD có màu trong `stroke_mask`, giãn khung chữ xoay 90°/270° đúng theo trục dọc kèm căn giữa bounding-box chống cắt dấu tiếng Việt, và tránh cảnh báo `TINY_FONT` giả khi cỡ gốc vốn `< 16px`.
- `pdf_builder.py`: tính đúng cỡ chữ lớp tìm kiếm ẩn cho nhãn xoay 90°/270° theo bề rộng dải chữ (`rect.width`) và cỡ hiển thị thực tế (`size_px`).
- `tests/`: bổ sung 5 bài kiểm thử hồi quy cho TSV chứa dấu `"`, ô chia chéo, nhãn xoay 90°, cắt lẹm gạch chân tiêu đề và lọc nét chữ `[`/`]`.

## [0.1.0] - 2026-11-29
### Added
- Khởi tạo kiến trúc **Luka-Canvas** (công cụ dịch PDF giữ nguyên 100% bố cục, bảng biểu, số liệu và bản vẽ CAD cho AI Agent trên Windows x64, Python 3.12.7):
  - `prepare_engine.py`, `ocr_parser.py`, `layout_barriers.py`: chế độ lai tự động (đọc lớp chữ native cho PDF điện tử; tự kích hoạt Tesseract 5.4.0 `--psm 11` song song đa nhân cho trang scan hoặc PDF chữ chuyển đường cong vector), trích rào chắn đường viền bảng vector (gộp đoạn thẳng hàng), lọc nhiễu `|` dọc bảng, và fallback `ocr-region` phóng đại 2× kèm dò xoay 0°/90°/270°.
  - `render_engine.py`: tham chiếu khung gọn theo `span_ids`, tự khớp ô bảng vector khép kín, xóa nền thông minh 3 chế độ (`solid`, `gradient_v`, `stroke_mask`), chuẩn hóa tiếng Việt `NFC`, fallback từng ký tự từ `NotoSans`/`NotoSans-Condensed` sang `DejaVuSans` (`≤ ≥ Φ ①–⑩`), xoay 4 góc `0/90/180/270` và báo cáo Auto-QA (`OVERFLOW`, `TINY_FONT`, `BOX_COLLISION`, `INVALID_SPAN_ID`).
  - `pdf_builder.py`: ghép PDF tuần tự ít RAM bằng PyMuPDF, giữ nguyên trang vector chưa dịch, nén thông minh theo trang, mặc định nhúng lớp chữ tiếng Việt ẩn tìm kiếm được (`--searchable`), tự đánh số `_2`/`_3` và dọn `work\` an toàn.
  - Kế thừa hệ thống bảo vệ đường dẫn (`path_guards.py`, `output_paths.py`, `transcript.py`, `_path_guards.ps1`), 2 wrapper PowerShell mỏng (`prepare_pdf.ps1`, `render_pdf.ps1`), bộ skill `pdf-visual-vi` cùng adapter chuẩn Antigravity 2.0 & Claude Code.
  - Script `fetch_tesseract.ps1` (khóa SHA-256 + tự cắt 25/51 DLL training thừa qua bảng PE import), `build_tool.ps1` (PyInstaller `--onedir`), CI/Release GitHub Actions và bộ kiểm thử tự động.
