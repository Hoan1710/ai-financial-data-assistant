# Nguyễn Tiến Hưởng · 24022352 | Hiểu câu hỏi và câu hỏi tiếp

[Hướng dẫn chung và sơ đồ thư mục](../AGENTS.md)

**Hưởng chịu trách nhiệm trả lời câu “Người dùng thực sự muốn xem gì?”.** Hưởng sửa `src/hieu_cau/` và tài liệu này. Nhận tên mã và chỉ tiêu do Đức chốt. Gửi cho Hoan một yêu cầu viết đủ ý để Hoan có thể lấy số ngay. Đức Anh chỉ cần chuyển nội dung câu hỏi, mã đang chọn và lượt trả lời gần nhất tới chỗ Hoan nối các phần.

## Tuần 1 · Viết lại câu hỏi sao cho người khác làm được

1. Mời mỗi thành viên góp hai câu bằng cách họ thường nói. Ghi cả cách viết tắt như “LNST” và câu ngắn như “còn năm ngoái?”. Chọn ví dụ cho tra cứu, so sánh, tăng giảm, xếp hạng và hai điều kiện tìm doanh nghiệp trong hướng dẫn chung.
2. Với mỗi câu, điền bằng lời: công ty nào, chỉ tiêu gì, năm nào, so với năm nào, tìm điều kiện gì, muốn số tiền hay phần trăm. Gạch chân những từ trong câu dẫn tới lựa chọn đó. Nếu người dùng nói “lãi”, hỏi muốn xem lãi gộp hay lãi sau thuế.
3. Cuối buổi 2 giao Hoan một ví dụ. Chẳng hạn, sau câu tìm doanh nghiệp có lãi nhưng tiền kinh doanh âm trong năm 2025, “Còn 2024?” phải giữ danh sách và cả hai điều kiện. Cuối tuần giao danh sách các tình huống để Hoan và Đức Anh đọc lại.

## 10 câu hỏi mẫu và cách hiểu mong đợi

Đây là bản nháp tự soạn cho tuần 1, dùng để trao đổi cách hiểu và thống nhất yêu cầu bàn giao với Hoan; chưa phải kết quả chạy thử. MWG, FRT, PNJ và DGW là danh sách dự kiến, cần đối chiếu danh mục Đức chốt. Các câu dùng báo cáo hợp nhất theo năm. Tên trường và mã định danh chỉ tiêu sẽ thống nhất với Hoan và Đức trước khi triển khai.

Câu 1–7 và câu 10 được xét độc lập. Câu 7 → 8 → 9 tạo thành một chuỗi hỏi tiếp, mỗi lượt kế thừa yêu cầu của lượt vừa trả lời thành công. Phạm vi kế thừa là toàn bộ danh sách đã xét, kể cả mã không thỏa điều kiện, không chỉ các mã có trong bảng kết quả.

### Câu hỏi và yêu cầu đầy đủ

| STT | Câu hỏi mẫu | Ngữ cảnh trước | Mã cần xét | Chỉ tiêu cần đọc | Năm cần đọc | Phép và điều kiện | Dạng kết quả mong đợi |
|---|---|---|---|---|---|---|---|
| 1 | Doanh thu thuần của MWG năm 2025 là bao nhiêu tỷ đồng? | Không cần | MWG | Doanh thu thuần | 2025 | Tra cứu giá trị | Số tiền, tỷ đồng |
| 2 | Cho tôi xem LNST của FRT năm 2024. | Không cần | FRT | Lợi nhuận sau thuế; “LNST” là cách viết tắt | 2024 | Tra cứu giá trị | Số tiền kèm đơn vị hiển thị rõ; câu chưa yêu cầu đơn vị cụ thể |
| 3 | Năm 2025, MWG và FRT có lợi nhuận gộp chênh nhau bao nhiêu tỷ đồng? | Không cần | MWG, FRT | Lợi nhuận gộp | 2025 | So sánh hai giá trị; lấy độ chênh lệch tuyệt đối, chỉ rõ mã nào cao hơn hoặc hai mã bằng nhau | Hai số gốc và mức chênh lệch, tỷ đồng |
| 4 | Doanh thu thuần của PNJ năm 2025 tăng hay giảm bao nhiêu tỷ đồng so với năm 2024? | Không cần | PNJ | Doanh thu thuần | Năm gốc 2024; năm sau 2025 | Tính giá trị 2025 trừ giá trị 2024; xác định tăng, giảm hoặc không đổi | Hai số gốc và chênh lệch bằng tiền, tỷ đồng |
| 5 | Lợi nhuận sau thuế của DGW năm 2025 tăng hay giảm bao nhiêu phần trăm so với năm 2024? | Không cần | DGW | Lợi nhuận sau thuế | Năm gốc 2024; năm sau 2025 | Tính (giá trị 2025 − giá trị 2024) / giá trị 2024 × 100 khi năm gốc dương | Hai số gốc kèm đơn vị và mức tăng/giảm phần trăm; nếu gốc không dương, xử lý theo quy tắc bên dưới |
| 6 | Xếp MWG, FRT, PNJ và DGW theo doanh thu thuần năm 2025 từ cao xuống thấp. | Không cần | MWG, FRT, PNJ, DGW | Doanh thu thuần | 2025 | Xếp giảm dần; giá trị bằng nhau có cùng hạng | Bảng mã, giá trị, đơn vị và hạng; ghi “trong các mã đã chọn” |
| 7 | Trong MWG và FRT, năm 2025 công ty nào có lãi sau thuế nhưng tiền thuần từ hoạt động kinh doanh âm? | Không cần | MWG, FRT | Lợi nhuận sau thuế; tiền thuần từ hoạt động kinh doanh | 2025 | Lọc đồng thời: lợi nhuận sau thuế > 0 VÀ tiền thuần từ hoạt động kinh doanh < 0 | Các mã thỏa điều kiện cùng cả hai số và đơn vị; số mã đủ dữ liệu trên tổng 2 mã |
| 8 | Còn năm 2024 thì sao? | Câu 7 vừa được trả lời | MWG, FRT | Lợi nhuận sau thuế; tiền thuần từ hoạt động kinh doanh | 2024, thay cho 2025 | Giữ phép lọc và cả hai điều kiện của câu 7, chỉ đổi năm | Các mã thỏa điều kiện cùng cả hai số và đơn vị; số mã đủ dữ liệu trên tổng 2 mã |
| 9 | Thêm PNJ vào nữa. | Câu 8 vừa được trả lời | MWG, FRT, PNJ | Lợi nhuận sau thuế; tiền thuần từ hoạt động kinh doanh | 2024, giữ từ câu 8 | Thêm PNJ vào danh sách; giữ phép lọc và cả hai điều kiện; xét lại toàn bộ 3 mã | Các mã thỏa điều kiện cùng cả hai số và đơn vị; số mã đủ dữ liệu trên tổng 3 mã |
| 10 | Trong MWG, FRT, PNJ và DGW, công ty nào có doanh thu thuần năm 2025 tăng nhưng tỷ lệ lợi nhuận gộp trên doanh thu thuần giảm so với năm 2024? | Không cần | MWG, FRT, PNJ, DGW | Doanh thu thuần; lợi nhuận gộp | Năm gốc 2024; năm sau 2025 | Lọc đồng thời: doanh thu 2025 > doanh thu 2024 VÀ tỷ lệ lợi nhuận gộp/doanh thu 2025 < tỷ lệ năm 2024; tỷ lệ chỉ tính khi doanh thu của từng năm dương | Các mã thỏa điều kiện, doanh thu và lợi nhuận gộp hai năm, tỷ lệ hai năm và chênh lệch tỷ lệ theo điểm phần trăm; số mã đủ dữ liệu trên tổng 4 mã |

### Từ ngữ dẫn tới cách hiểu

Các cụm được gạch chân là dấu hiệu cần nhận diện; tên mã và năm cũng được lấy trực tiếp từ câu nếu có.

| Câu | Dấu hiệu và ý nghĩa |
|---|---|
| 1 | <u>Doanh thu thuần</u> xác định chỉ tiêu; <u>bao nhiêu tỷ đồng</u> yêu cầu số tiền theo tỷ đồng. |
| 2 | <u>LNST</u> được hiểu là lợi nhuận sau thuế. |
| 3 | <u>lợi nhuận gộp</u> xác định chỉ tiêu; <u>chênh nhau bao nhiêu tỷ đồng</u> yêu cầu độ chênh bằng tiền, không phải phần trăm. |
| 4 | <u>tăng hay giảm bao nhiêu tỷ đồng</u> yêu cầu chênh lệch bằng tiền; <u>so với năm 2024</u> xác định năm gốc. |
| 5 | <u>bao nhiêu phần trăm</u> yêu cầu tốc độ tăng/giảm; <u>so với năm 2024</u> xác định mẫu số là giá trị năm 2024. |
| 6 | <u>Xếp</u> và <u>từ cao xuống thấp</u> yêu cầu xếp hạng giảm dần theo doanh thu thuần. |
| 7 | <u>có lãi sau thuế</u> nghĩa là lợi nhuận sau thuế > 0; <u>tiền thuần từ hoạt động kinh doanh âm</u> nghĩa là tiền kinh doanh < 0; <u>nhưng</u> nối hai điều kiện phải cùng đúng. |
| 8 | <u>Còn năm 2024</u> yêu cầu thay năm và kế thừa phạm vi, chỉ tiêu, phép và điều kiện từ lượt trước. |
| 9 | <u>Thêm PNJ</u> yêu cầu bổ sung mã, giữ các mã cũ và phần còn lại của yêu cầu trước. |
| 10 | <u>doanh thu thuần ... tăng</u> là so số tiền doanh thu; <u>tỷ lệ lợi nhuận gộp trên doanh thu thuần giảm</u> là so tỷ lệ hai năm, không phải chỉ so số tiền lợi nhuận gộp. |

### Quy tắc bàn giao và trường hợp cần hỏi lại

- Câu nêu rõ mã thì dùng mã trong câu, kể cả khi giao diện đang chọn danh sách khác. Gửi phạm vi đã hiểu để màn hình hiển thị.
- Với câu 8 đứng riêng hoặc sau thao tác bắt đầu lại, hỏi: “Bạn muốn xem chỉ tiêu hoặc điều kiện nào cho những mã nào trong năm 2024?”. Với câu 9 không có ngữ cảnh, có thể nhận PNJ nhưng phải hỏi tiếp chỉ tiêu hoặc điều kiện và năm cần xét, không tự khôi phục danh sách cũ.
- Với cách nói “lãi” chưa rõ nghĩa, hỏi: “Bạn muốn xem lãi gộp hay lợi nhuận sau thuế?”. Nếu cả câu và lựa chọn trên màn hình đều thiếu mã, hỏi: “Bạn muốn xét mã nào?”.
- Phân biệt thiếu thông tin trong câu hỏi với thiếu số liệu: yêu cầu đã rõ thì chuyển Hoan kiểm dữ liệu, không tự điền số hoặc đổi mã. Với câu 7–10, gửi đủ các chỉ tiêu cần kiểm và toàn bộ danh sách; Hoan báo riêng mã thiếu dữ liệu và phân biệt không có mã phù hợp với chưa đủ dữ liệu để kết luận.
- Với câu 5, nếu giá trị năm 2024 bằng 0 hoặc âm, không tính tăng trưởng phần trăm; yêu cầu trả hai số và chênh lệch bằng tiền nếu đủ dữ liệu, kèm lý do không có phần trăm. Với câu 10, nếu doanh thu một trong hai năm không dương thì không tính tỷ lệ lãi gộp để kết luận điều kiện.
- Nguồn cho từng số, kiểm tra dữ liệu và tính toán do Hoan nối với dữ liệu của Đức. Bảng trên mô tả ý định cần bàn giao; không khẳng định mã nào thực tế thỏa điều kiện.
- Nếu dùng bộ 10 câu này làm ví dụ hướng dẫn AI, soạn bộ 20 câu công khai khác trong `src/hieu_cau/cau_thu.csv`. Bộ 24 câu chấm cuối vẫn do Đức Anh giữ riêng.

## Mẫu bàn giao đề xuất: Hưởng → Hoan

**Trạng thái: bản đề xuất `huong-de-xuat-0.1`, chưa được Hoan, Đức và Đức Anh xác nhận.** Mẫu này mô tả yêu cầu tính, không thay thế mẫu kết quả chung do Hoan phụ trách. Tên trường, mã chỉ tiêu và đơn vị dưới đây là đề xuất để thảo luận; chưa phải giao diện đã triển khai.

### 1. Đầu vào phần hiểu câu hỏi

| Trường | Kiểu và ý nghĩa |
|---|---|
| `cau_hoi` | Chuỗi nguyên văn người dùng nhập. |
| `ma_dang_chon` | Danh sách mã trên giao diện, có thể rỗng. |
| `yeu_cau_truoc` | Yêu cầu đầy đủ của lượt gần nhất đã trả lời thành công, hoặc `null`; không dùng riêng danh sách mã lọt vào bảng kết quả. |
| `bat_dau_lai` | Boolean; nếu `true`, bỏ qua `yeu_cau_truoc`. Danh sách đang chọn trên giao diện vẫn lấy từ `ma_dang_chon` của lượt hiện tại. |

### 2. Đầu ra gửi Hoan

Mọi phản hồi đều có các trường sau. Chỉ chuyển sang tính khi `trang_thai = "san_sang"`.

| Trường | Kiểu và quy tắc |
|---|---|
| `phien_ban_mau` | Chuỗi `huong-de-xuat-0.1`, để nhận biết định dạng. |
| `cau_hoi_goc` | Chuỗi nguyên văn, phục vụ đối chiếu lỗi hiểu câu. |
| `trang_thai` | Một trong `san_sang`, `can_hoi_lai`, `ngoai_pham_vi`. |
| `yeu_cau` | Đối tượng đầy đủ theo bảng dưới khi sẵn sàng; `null` khi cần hỏi lại hoặc ngoài phạm vi. |
| `truong_can_lam_ro` | Danh sách tên trường còn thiếu/mơ hồ; rỗng khi sẵn sàng hoặc ngoài phạm vi. |
| `thong_diep` | Câu hỏi làm rõ hoặc lời giải thích ngoài phạm vi; `null` khi sẵn sàng. |

| Trường trong `yeu_cau` | Kiểu và ý nghĩa |
|---|---|
| `ma` | Danh sách mã không trùng, viết hoa, không rỗng. |
| `pham_vi_bao_cao` | `hop_nhat_nam`, phạm vi cố định của sản phẩm. |
| `chi_tieu` | Danh sách mã chỉ tiêu gốc cần đọc, gồm cả chỉ tiêu tạo điều kiện. |
| `nam` | Số nguyên, năm cần xem hoặc năm sau trong phép so sánh thời gian. |
| `nam_goc` | Số nguyên khi cần so hai năm; `null` với tra cứu, so mã, xếp hạng hoặc lọc cùng năm. |
| `phep` | Một trong các phép được định nghĩa bên dưới. |
| `dieu_kien` | Danh sách mã điều kiện; rỗng nếu không lọc. Khi có nhiều điều kiện, tất cả phải đồng thời đúng (VÀ). |
| `don_vi_tien` | `dong`, `trieu_dong` hoặc `ty_dong`; `null` nếu câu không yêu cầu đơn vị cụ thể, để Hoan dùng quy ước hiển thị chung có ghi đơn vị. Đây là đơn vị trình bày, không thay đổi đơn vị gốc của dữ liệu. |

Không gửi mã thực thi hay biểu thức Python do AI tự sinh. Hoan xử lý các mã phép/điều kiện đã thống nhất bằng Pandas. Đơn vị phần trăm hoặc điểm phần trăm được xác định theo phép/điều kiện, không đặt vào `don_vi_tien`.

### 3. Danh mục đề xuất và ý nghĩa phép tính

| Mã chỉ tiêu đề xuất | Tên chỉ tiêu cần Đức xác nhận |
|---|---|
| `doanh_thu_thuan` | Doanh thu thuần (nhận cả `Doanh thu`, `DTT`, tên đầy đủ theo BCKQKD) |
| `loi_nhuan_gop` | Lợi nhuận gộp (nhận cả `Lãi gộp`, `LNG`, tên đầy đủ theo BCKQKD) |
| `loi_nhuan_sau_thue` | Lợi nhuận sau thuế (nhận cả `LNST`, `Lãi sau thuế`, `Lãi ròng`, `TNDN`) |
| `tien_thuan_hdkd` | Tiền thuần từ hoạt động kinh doanh (nhận cả `Dòng tiền kinh doanh`, `CFO`, `Lưu chuyển tiền thuần từ HĐKD`) |

| Mã phép | Dữ liệu cần có và cách hiểu |
|---|---|
| `tra_cuu` | Một hoặc nhiều mã, một chỉ tiêu, một năm; trả giá trị từng mã. |
| `so_sanh` | Đề xuất trước mắt cho đúng hai mã, một chỉ tiêu, một năm; trả hai số, độ chênh lệch tuyệt đối và mã cao hơn hoặc bằng nhau. |
| `tang_giam_tien` | Một chỉ tiêu ở `nam_goc` và `nam`, tính năm sau trừ năm gốc cho từng mã. |
| `tang_giam_phan_tram` | Một chỉ tiêu ở hai năm, tính (năm sau − năm gốc) / năm gốc × 100 khi gốc dương. Gốc bằng 0 hoặc âm: trả hai số và chênh lệch bằng tiền nếu tính được, kèm lý do không tính phần trăm. |
| `xep_hang_giam` | Một chỉ tiêu, một năm; xếp từ cao xuống thấp trong các mã đã chọn. Giá trị bằng nhau cùng hạng; đề xuất hạng 1, 1, 3 để Hoan xác nhận. |
| `loc_dieu_kien` | Danh sách điều kiện không rỗng; đọc đủ chỉ tiêu và năm mà từng điều kiện yêu cầu. |

| Mã điều kiện | Dữ liệu và quy tắc |
|---|---|
| `lnst_duong` | `loi_nhuan_sau_thue` ở `nam` > 0. |
| `tien_kinh_doanh_am` | `tien_thuan_hdkd` ở `nam` < 0. Có thể dùng riêng, không tự thêm `lnst_duong`. |
| `doanh_thu_tang` | `doanh_thu_thuan` ở `nam` > giá trị ở `nam_goc`. |
| `ty_le_lai_gop_giam` | Đọc `doanh_thu_thuan` và `loi_nhuan_gop` ở cả hai năm; so lợi nhuận gộp/doanh thu. Chỉ tính khi doanh thu cả hai năm dương; trả các số gốc, hai tỷ lệ và chênh lệch theo điểm phần trăm. |

### 4. Ví dụ yêu cầu đầy đủ

Ví dụ A — câu 7, sẵn sàng chuyển Hoan:

```json
{
  "phien_ban_mau": "huong-de-xuat-0.1",
  "cau_hoi_goc": "Trong MWG và FRT, năm 2025 công ty nào có lãi sau thuế nhưng tiền thuần từ hoạt động kinh doanh âm?",
  "trang_thai": "san_sang",
  "yeu_cau": {
    "ma": ["MWG", "FRT"],
    "pham_vi_bao_cao": "hop_nhat_nam",
    "chi_tieu": ["loi_nhuan_sau_thue", "tien_thuan_hdkd"],
    "nam": 2025,
    "nam_goc": null,
    "phep": "loc_dieu_kien",
    "dieu_kien": ["lnst_duong", "tien_kinh_doanh_am"],
    "don_vi_tien": null
  },
  "truong_can_lam_ro": [],
  "thong_diep": null
}
```

Ví dụ B — sau khi A được trả lời, người dùng hỏi “Còn năm 2024 thì sao?”. Phản hồi vẫn chứa toàn bộ yêu cầu, không chỉ phần thay đổi:

```json
{
  "phien_ban_mau": "huong-de-xuat-0.1",
  "cau_hoi_goc": "Còn năm 2024 thì sao?",
  "trang_thai": "san_sang",
  "yeu_cau": {
    "ma": ["MWG", "FRT"],
    "pham_vi_bao_cao": "hop_nhat_nam",
    "chi_tieu": ["loi_nhuan_sau_thue", "tien_thuan_hdkd"],
    "nam": 2024,
    "nam_goc": null,
    "phep": "loc_dieu_kien",
    "dieu_kien": ["lnst_duong", "tien_kinh_doanh_am"],
    "don_vi_tien": null
  },
  "truong_can_lam_ro": [],
  "thong_diep": null
}
```

Sau B, với “Thêm PNJ vào nữa.”, trả cùng cấu trúc B, đổi `cau_hoi_goc` theo câu mới và `yeu_cau.ma` thành `["MWG", "FRT", "PNJ"]`. Giữ năm 2024 và cả hai điều kiện. Nếu PNJ đã có thì không thêm lần hai.

Ví dụ C — câu mơ hồ “Lãi của MWG năm 2025 là bao nhiêu?”:

```json
{
  "phien_ban_mau": "huong-de-xuat-0.1",
  "cau_hoi_goc": "Lãi của MWG năm 2025 là bao nhiêu?",
  "trang_thai": "can_hoi_lai",
  "yeu_cau": null,
  "truong_can_lam_ro": ["chi_tieu"],
  "thong_diep": "Bạn muốn xem lãi gộp hay lợi nhuận sau thuế?"
}
```

### 5. Quy tắc kiểm tra và ngữ cảnh

- Với câu mới, ưu tiên mã nêu trong câu; nếu không nêu mã thì dùng `ma_dang_chon`. Không có cả hai thì hỏi lại. Không tự lấy năm hiện tại hoặc năm có dữ liệu mới nhất khi câu thiếu năm.
- Chỉ kế thừa khi nhận diện thao tác hỏi tiếp đổi năm hoặc thêm mã. Câu mới độc lập không tự mang điều kiện từ lượt trước sang. Nếu không chắc câu mới hay hỏi tiếp, hỏi làm rõ.
- Câu hỏi tiếp phải trả đủ yêu cầu sau thay đổi. Với phép so hai năm, đổi năm nhưng không rõ có đổi năm gốc hay không thì hỏi lại, không tự suy diễn. Sau bắt đầu lại, không kế thừa lượt cũ.
- `can_hoi_lai` và `ngoai_pham_vi` đi thẳng tới màn hình, không chạy tính và không ghi đè yêu cầu gần nhất đã trả lời thành công. Khi hỏi lại, gửi kèm câu gốc và phần làm rõ ở lượt sau để phân tích lại đầy đủ; không dùng phản hồi thiếu thông tin làm ngữ cảnh thành công.
- Câu hỏi quý, báo cáo riêng lẻ hoặc chỉ tiêu ngoài bốn chỉ tiêu đã chốt nhận `ngoai_pham_vi`, `yeu_cau = null` và thông điệp giải thích phạm vi hỗ trợ. Mã lạ cần đối chiếu danh mục Đức; nếu chưa xác định được mã người dùng muốn nói thì hỏi lại.
- Thiếu số liệu ở mã/năm đã xác định không phải lỗi hiểu câu: vẫn gửi yêu cầu đầy đủ cho Hoan. Hoan chịu trách nhiệm số mã kiểm được, danh sách thiếu số, kết quả không có mã phù hợp, nguồn và bản dữ liệu. Lượt tra cứu đã được xử lý và trả lời rõ thiếu dữ liệu vẫn có thể giữ phạm vi để hỏi tiếp.
- Kiểm tra trước khi chuyển tính: mã và chỉ tiêu không rỗng; năm xác định; phép hai năm có `nam_goc`; điều kiện có đủ chỉ tiêu phụ thuộc; phép và mã điều kiện thuộc danh mục. Không coi giá trị 0 là thiếu dữ liệu.

### 6. Các điểm đề nghị nhóm xác nhận

| Người xác nhận | Câu hỏi cần chốt | Trạng thái |
|---|---|---|
| Hoan | Cấu trúc đầu ra, danh mục phép/điều kiện, quy ước đơn vị mặc định và đồng hạng có dùng được cho phần tính không? | Chờ xác nhận |
| Đức | Tên/mã của bốn chỉ tiêu và danh sách mã hỗ trợ có khớp danh mục dữ liệu không? | Đã khớp theo `data/v1/danh_muc.csv` (`tien_thuan_hdkd`, 4 mã `MWG`, `FRT`, `PNJ`, `DGW` và các `ten_goi_khac`) |
| Đức Anh | Có gửi đủ câu hỏi, mã đang chọn, yêu cầu lượt đã trả lời và tín hiệu bắt đầu lại; có hiển thị trực tiếp câu hỏi làm rõ không? | Chờ xác nhận |

Ví dụ trước/sau để Hoan xem: trước đây “Còn 2024?” chỉ có phần phân tích bằng lời trong bộ 10 câu; bản đề xuất chuyển thành đối tượng đầy đủ như ví dụ B để phần tính không cần đọc lại câu trước. Sau khi nhóm xác nhận, Hưởng cập nhật bản đề xuất này và triển khai trong `src/hieu_cau/`; mẫu kết quả chung ở `src/tinh_so/` do Hoan quyết định cập nhật.

## Tuần 2 · Từ câu hỏi tiếng Việt đến yêu cầu tính

- Dùng một công cụ AI nhóm truy cập được, cho xem tên chỉ tiêu và vài ví dụ về cách điền yêu cầu. Với câu quen thuộc, chuẩn bị cách nhận từ viết tắt và tên mã để bản trình diễn vẫn xử lý được câu cơ bản khi dịch vụ AI gián đoạn.
- Chuẩn bị **20 câu công khai** để tìm lỗi, khác những câu đưa cho mô hình xem làm ví dụ. Lưu câu, lượt hỏi trước (nếu có), cách hiểu đúng và lý do trong `src/hieu_cau/cau_thu.csv`. Đức Anh tự soạn 24 câu riêng để chấm cuối.
- Nối câu so sánh đầu tiên với Hoan. Người dùng chọn hai mã nhưng câu chỉ đích danh một mã thì dùng mã nêu trong câu và hiển thị phạm vi đã hiểu. Khi cả hai nơi đều bỏ trống, hỏi người dùng muốn xét mã nào. Câu mơ hồ trả lời bằng một câu hỏi ngắn đúng chỗ thiếu.

### Bộ 20 câu thử công khai đã soạn

Tệp: [`src/hieu_cau/cau_thu.csv`](../src/hieu_cau/cau_thu.csv). Đây là đầu vào và đáp án hiểu câu mong đợi theo bản đề xuất `huong-de-xuat-0.1`, chưa phải kết quả chạy mô hình hay số liệu tài chính đã kiểm chứng. Không dùng các câu này làm ví dụ trong hướng dẫn AI nếu tiếp tục dùng chúng để đo khả năng hiểu câu. Bộ 24 câu chấm cuối do Đức Anh giữ riêng.

- HT01–HT03: tra cứu, từ viết tắt, đơn vị, ưu tiên mã trong câu và dùng mã đang chọn.
- HT04–HT05: so sánh và xếp hạng trong danh sách đã chọn.
- HT06–HT08: tăng giảm; HT06/HT07 phân biệt số tiền với phần trăm; HT08 hỏi số tiền lãi gộp, khác tỷ lệ ở HT11.
- HT09–HT11: tìm doanh nghiệp; HT09/HT10 phân biệt hai điều kiện với chỉ dòng tiền âm; HT11 so doanh thu tăng và tỷ lệ lãi gộp giảm.
- HT12–HT15: đổi năm, thêm mã, đổi năm sau khi thêm mã và bắt đầu lại.
- HT16–HT19: lãi mơ hồ, thiếu mã, thiếu năm và thêm mã không có ngữ cảnh.
- HT20: yêu cầu theo quý ngoài phạm vi.

Mỗi dòng gồm `ma_cau`, `nhom`, `cau_hoi`, `ma_dang_chon`, `yeu_cau_truoc`, `bat_dau_lai`, `phan_hoi_mong_doi`, `ly_do`. Các cột danh sách/đối tượng dùng JSON; `yeu_cau_truoc` là chính đối tượng yêu cầu, không phải toàn bộ phản hồi. `bat_dau_lai` dùng chuỗi `true`/`false`, cần chuyển thành boolean khi đọc, không dùng trực tiếp độ đúng/sai của chuỗi.

Từng dòng có ngữ cảnh đầy đủ và chạy độc lập. HT12–HT14 mô tả các bước sau HT09 → HT12 → HT13; HT15 cố ý mang ngữ cảnh cũ nhưng bật bắt đầu lại để kiểm việc bỏ ngữ cảnh. Khi đọc bằng Python, dùng `csv.DictReader` với `encoding="utf-8-sig"`, rồi `json.loads` cho các cột JSON.

Khi chạy bộ xử lý, so đầu ra với `phan_hoi_mong_doi`: kiểm trạng thái, toàn bộ phạm vi và yêu cầu; với câu hỏi lại, kiểm đúng trường thiếu và ý nghĩa lời hỏi, không bắt buộc trùng nguyên văn. Danh sách mã/chỉ tiêu/điều kiện so theo tập nếu thứ tự không ảnh hưởng phép; riêng thứ tự hai mã trong phép so sánh cần giữ theo câu. Những tình huống thiếu số liệu, gốc không dương, doanh thu bằng 0 hoặc đồng hạng cần kiểm tiếp ở phần tính bằng bộ dữ liệu đối chứng, không suy ra từ bộ câu hỏi này.

### Bản xử lý bằng quy tắc và kết quả kiểm tra ngày 30/11/2026

Đã triển khai [`doc_cau_hoi.py`](../src/hieu_cau/doc_cau_hoi.py) bằng thư viện chuẩn Python, kiểm tra với Python 3.10.11. Đây là bản xử lý cơ bản khi chưa tích hợp AI; chưa ghép phần tính hoặc giao diện. Mẫu bàn giao và danh mục mã vẫn đang là đề xuất chờ nhóm xác nhận.

Từ thư mục gốc dự án, chạy một câu:

```powershell
python src/hieu_cau/doc_cau_hoi.py "Doanh thu thuần của MWG năm 2025 là bao nhiêu tỷ đồng?"
python src/hieu_cau/doc_cau_hoi.py "LNST năm 2024 bao nhiêu?" --ma MWG FRT
```

Chạy lại bộ công khai và kiểm tra hồi quy:

```powershell
python src/hieu_cau/doc_cau_hoi.py --kiem-tra
python -m unittest src.hieu_cau.test_doc_cau_hoi -v
```

Để Hoan gọi trực tiếp từ Python, chạy trong môi trường có thư mục gốc dự án trong đường dẫn import:

```python
from src.hieu_cau.doc_cau_hoi import doc_cau_hoi

phan_hoi = doc_cau_hoi(
    cau_hoi="Còn năm 2024 thì sao?",
    ma_dang_chon=[],
    yeu_cau_truoc=yeu_cau_cua_luot_da_tra_loi,
    bat_dau_lai=False,
)
# Chỉ gọi phần tính nếu phan_hoi["trang_thai"] == "san_sang".
```

`yeu_cau_truoc` là đối tượng bên trong trường `yeu_cau`, có đủ phạm vi đã xét. Hàm không sửa ngữ cảnh đầu vào, không lưu hội thoại và không gọi phần tính. Hoan/Đức Anh chỉ lưu yêu cầu mới sau khi lượt đó được xử lý và trả lời. Có thể truyền `ma_hop_le` để thay danh sách MWG, FRT, PNJ, DGW khi Đức chốt danh mục.

Kết quả kiểm tra của bản hiện tại:

- Bộ công khai: **20/20 đạt cấu trúc mong đợi** (trạng thái, yêu cầu, trường cần làm rõ). Đã đọc lại các lời hỏi: chúng hỏi đúng phần thiếu; phép kiểm tự động không chấm chất lượng ngôn ngữ bằng so chuỗi nguyên văn.
- **13 bài kiểm tra tự động đạt**, gồm bài chạy 20 câu công khai và các bài riêng kiểm giữ phạm vi, thêm mã trùng, bắt đầu lại, không sửa đầu vào, không kế thừa điều kiện sang câu mới, năm gốc mơ hồ, mã lạ, phủ định/HOẶC và ngoài phạm vi.
- Lượt công khai đầu tiên đạt 18/20: HT01 hiểu nhầm “số” thành “so”, HT11 hiểu “tỷ lệ” thành đơn vị tỷ đồng. Đã sửa và chạy lại cả bộ; thêm kiểm tra phân biệt “dòng tiền” với đơn vị đồng.

Giới hạn còn lại: bộ công khai đã được dùng để phát triển quy tắc nên 20/20 không phải độ chính xác trên câu mới, không thay kết quả chấm kín 24 câu. Quy tắc chỉ nhận các cách diễn đạt đã hỗ trợ, chưa phải bộ hiểu tiếng Việt tổng quát; cách hỏi mới vẫn có thể hiểu sai và cần được ghi lại. Chưa có AI, chưa nhận câu trả lời làm rõ tự do theo hội thoại; người dùng có thể gửi lại câu đầy đủ sau khi được hỏi. Thay đổi năm của yêu cầu so hai năm sẽ hỏi lại năm sau/năm gốc. Phủ định, điều kiện HOẶC hoặc cách biểu diễn ngoài danh mục được yêu cầu làm rõ; chưa triển khai xếp hạng tăng dần hay truy vấn tỷ lệ lãi gộp độc lập. Chưa kiểm số thật, nguồn hoặc phiếu xuất.

## Tuần 3 · Giữ đúng ý khi người dùng đổi cách hỏi

| Buổi | Hưởng làm gì? | Bằng chứng bàn giao |
|---|---|---|
| 1 | Nhận diện “có lãi mà tiền kinh doanh âm” và các cách nói tương đương. Thử thêm câu chỉ hỏi dòng tiền âm để bảo đảm không tự thêm điều kiện lãi dương. | Hoan nhận hai yêu cầu khác nhau và biết phải đọc hai chỉ tiêu hay một chỉ tiêu. |
| 2 | Làm hai lượt hỏi tiếp: “còn năm 2024?” và “thêm PNJ vào nữa”. Thử đổi năm sau khi thêm mã và bấm bắt đầu lại. | Đức Anh nhận ví dụ cho biết sau mỗi bước danh sách, năm và điều kiện nào còn hiệu lực. Sau khi xóa, câu thiếu thông tin phải hỏi lại. |
| 3 | Chạy 20 câu công khai. Đặc biệt phân biệt “lãi gộp giảm” với “tỷ lệ lãi gộp giảm”, “tăng mấy tỷ” với “tăng mấy phần trăm”. | Giao bảng câu đúng/sai, trường bị hiểu nhầm và cách hiểu mong đợi cho Hoan cùng Đức Anh. |
| 4 | Sửa lỗi lặp lại nhiều nhất, rồi thử lại cả 20 câu. Với cách gọi mới liên quan tới tên chỉ tiêu, gửi Đức ví dụ để xác nhận nghĩa. | Ghi một câu sửa được và kiểm lại ít nhất một câu gần giống từng đúng. Giữ phiên bản hoạt động tốt hơn cho buổi dùng thử. |
| 5 | Thử câu mới do thành viên khác tự đặt. Chốt hướng dẫn cho AI, ví dụ đã dùng và tên công cụ. | Đức Anh có thể chạy lại cùng cách hiểu; Hoan nhận danh sách câu nào phải hỏi lại hoặc nằm ngoài phạm vi. |

## Tuần 4 · Kiểm tra bằng lời người dùng thật

| Buổi | Hưởng làm gì? | Kết quả phải để lại |
|---|---|---|
| 1 | Giao bản chốt để Đức Anh chạy một câu công khai, một câu hỏi tiếp và một câu mơ hồ. | Đức Anh xác nhận mỗi câu dẫn tới đúng phạm vi trước khi mở bộ chấm riêng. |
| 2 | Sau lượt chấm 24 câu, xem từng lỗi do hiểu nhầm. Giữ cả câu gốc lẫn yêu cầu đã gửi Hoan. | Chọn hai ví dụ giải thích được vì sao sai. Nếu do công cụ AI gián đoạn, đánh dấu riêng để nhóm công bố đúng kết quả. |
| 3 | Nghe hai người dùng nói khi làm bài thử. Ghi nguyên cách họ hỏi ở vị trí họ phải dừng hoặc sửa câu. | Gửi Đức Anh thời điểm có vướng mắc và Hưng một ví dụ đủ rõ để giải thích trên slide. |
| 4 | Viết đoạn báo cáo ngắn cho Hưng gồm một câu hiểu đúng, một câu dễ nhầm và tác động tới kết quả. Sửa lời hỏi lại ở bản dùng thử nếu cần, ghi rõ khác biệt với bản đem chấm. | Người đọc biết hệ thống giữ lại điều gì khi đổi năm và hỏi lại điều gì khi gặp “lãi”. |
| 5 | Diễn tập một đoạn hỏi hai lượt bằng lời của người dùng, sau đó mở yêu cầu đã hiểu. | Cả nhóm có một ví dụ để giải thích AI hiểu câu ra sao và tại sao con số do Pandas tính. |

**Khi cần người khác sửa:** nếu yêu cầu đã ghi đúng “năm gốc 2024, năm sau 2025” mà phần trăm bị đảo dấu, gửi Hoan yêu cầu ấy kèm hai số. Nếu người dùng đã bấm bắt đầu lại nhưng ứng dụng vẫn gửi lượt cũ, báo Đức Anh bằng đúng chuỗi thao tác trên màn hình.
