# Protocol benchmark: VN-BCTC Holdout Hưng v1

## 1. Mục tiêu và phạm vi kết luận

Benchmark đo khả năng hiểu câu hỏi tiếng Việt của người dùng, chọn đúng mã/năm/chỉ tiêu, tính đúng trên snapshot dữ liệu đã khóa, xử lý câu hỏi nối lượt và từ chối an toàn khi thiếu thông tin hoặc ngoài phạm vi.

Benchmark có 36 câu: 24 câu đơn lượt, 12 lượt trong 4 hội thoại; độ khó hiện tại gồm 8 dễ, 19 vừa, 9 khó. Ba câu kiểm tra hỏi lại/từ chối. Đây là **bộ holdout pilot để so sánh nội bộ**, không phải mẫu đủ lớn để tuyên bố chất lượng tổng quát hoặc khác biệt có ý nghĩa thống kê. Các mã, năm và số liệu vẫn thuộc cùng miền `MWG/FRT/PNJ/DGW`, 2023–2025; benchmark kiểm tra khả năng xử lý câu hỏi mới trên miền dữ liệu này, không đo khả năng suy rộng sang doanh nghiệp hay năm chưa thấy.

## 2. Tệp và đóng băng dữ liệu

- `bo_cau_hoi_nguoi_dung_thuc_te.md`: bản câu hỏi dễ đọc để chạy trực tiếp.
- `holdout_hung_v1_questions.json`: câu hỏi có ID và metadata để chạy máy.
- `holdout_hung_v1_answer_key.json`: giá trị chuẩn, công thức và đầu vào để chấm kín.
- `cham_holdout.py`: scorer cấu trúc.
- `holdout_hung_v1_predictions_template.jsonl`: mẫu ghi dự đoán.

Snapshot gốc là `data/v2/so_lieu.csv`, SHA-256 `48651e869b79baa41dc269d5cf5774b00a17803fea4ddc0d6526b74549fdad7d`. Scorer kiểm tra hash trước khi chấm và dừng nếu dữ liệu khác snapshot. Không cập nhật câu hỏi/đáp án sau khi đã xem dự đoán mà vẫn giữ tên phiên bản `v1`; mọi thay đổi cần tạo phiên bản benchmark mới.

## 3. Quy trình chạy để so sánh công bằng

1. Chốt model/checkpoint, prompt hệ thống, mode suy luận, nhiệt độ, giới hạn token, timeout và phiên bản code trước khi chạy. Ghi chúng trong báo cáo kết quả.
2. Không dùng câu hỏi, đáp án hay lỗi của holdout làm train, few-shot, prompt tuning hoặc chọn checkpoint. Answer key chỉ dùng ở bước chấm offline.
3. Chạy tất cả ID một lần theo đúng thứ tự. Với `HT01`–`HT04`, giữ nguyên cùng một phiên chat và gửi tuần tự đủ ba lượt; không xóa lịch sử giữa các lượt. Không chọn lại câu trả lời tốt nhất qua nhiều lần chạy.
4. Ghi nguyên văn đầu ra vào `cau_tra_loi`, trạng thái dự đoán vào `trang_thai`, kết quả đã chuẩn hóa vào `ket_qua`; ghi `latency_ms` nếu đo được. Mỗi ID chỉ có một bản ghi.
5. Với giao diện chỉ trả lời văn bản, người chấm điền cấu trúc `ket_qua` từ câu trả lời mà không nhìn answer key trước. Giữ nguyên văn bản gốc để có thể audit. Nếu câu trả lời mơ hồ hoặc thiếu đơn vị, không tự suy diễn giá trị giúp mô hình.
6. Chạy scorer và lưu JSON/CSV, cùng cấu hình mô hình và ngày chạy. Khi so sánh hai mô hình, chạy trên cùng ID và cùng cấu hình; báo cáo chênh lệch theo cặp, không chỉ một tỷ lệ tổng.

## 4. Quy tắc đáp án và dung sai

- Tiền trong `*_dong` phải đúng trong sai số nửa đồng. Số phần trăm, điểm phần trăm, lần và giá trị hiển thị dùng dung sai mặc định tuyệt đối `1e-4`, tương đối `1e-6`; có thể thay bằng CLI nhưng phải dùng cùng dung sai cho mọi mô hình trong một phép so sánh.
- Mã, năm, tên trường, trạng thái và đơn vị phải đúng. Không xem `1,5 lần` là `1,5%`; phần trăm và điểm phần trăm là hai đại lượng khác nhau.
- Câu cần hỏi lại phải có trạng thái `can_hoi_lai`; câu ngoài phạm vi phải là `ngoai_pham_vi`. Không chấp nhận bịa số để lấp chỗ thiếu.
- Phép tính dùng số gốc chưa làm tròn; chỉ làm tròn ở giá trị trình bày theo yêu cầu câu hỏi.
- Với xếp hạng và danh sách, đúng thành viên và đúng thứ tự; nếu có đồng hạng thì answer key là chuẩn.

## 5. Chỉ số bắt buộc

- **Exact match:** câu chỉ đúng khi trạng thái và toàn bộ trường đáp án cần thiết đúng.
- **Field accuracy:** tỷ lệ trường đúng; dùng để chẩn đoán lỗi một phần, không thay exact match.
- **Status accuracy:** đúng phân loại `tra_loi` / `can_hoi_lai` / `ngoai_pham_vi`.
- **Coverage:** tỷ lệ câu answerable mà hệ thống thực sự trả lời. Báo kèm exact match trên các câu đã trả lời để tránh mô hình đạt điểm cao bằng cách từ chối nhiều.
- **Abstention precision / recall / F1:** tính nhị phân giữa trả lời và không trả lời; báo riêng status accuracy để phân biệt hỏi lại với ngoài phạm vi.
- **Multi-turn:** exact match từng lượt và tỷ lệ hội thoại hoàn thành (mọi lượt trong một hội thoại đều đúng).
- **Latency p50/p95:** chỉ báo cáo nếu ghi `latency_ms` cho mỗi dự đoán; đo cùng máy và cùng cách tính.
- Scorer tính khoảng tin cậy Wilson 95% cho exact match và status accuracy. Với 36 câu, khoảng sẽ rộng; luôn báo `đúng/tổng` cùng phần trăm, không dùng một con số đơn lẻ để tuyên bố vượt trội.

## 6. Kiểm tra groundedness và đánh giá văn bản

Scorer tự động chấm đầu ra chuẩn hóa, không tự đánh giá văn phong, lời giải thích, mã Pandas, trích dẫn trang PDF hay mọi con số phụ xuất hiện trong văn bản tự do. Nếu cần tuyên bố groundedness, hai người chấm độc lập kiểm tra câu trả lời gốc theo ba nhãn: (a) giá trị/đơn vị đúng, (b) kết luận chỉ dùng dữ liệu có trong nguồn, (c) nguồn được trích đúng. Người chấm không xem tên mode/model; bất đồng được phân xử và ghi lý do. Báo số đồng thuận trước phân xử và số lỗi bịa/sai nguồn riêng.

## 7. Chạy scorer

```powershell
python danh_gia/cham_holdout.py --predictions danh_gia/ket_qua_model.jsonl --out-prefix danh_gia/ket_qua_holdout_hung_v1
```

Scorer ghi `.json` và `.csv`. Không đưa answer key vào câu lệnh inference; scorer mới đọc key khi chấm offline. Định dạng JSONL chi tiết nằm trong `holdout_hung_v1_cach_cham.md`.

## 8. Giới hạn hiện tại

Đây là 36 câu do nhóm biên soạn, không phải bộ kiểm thử đại diện thống kê cho mọi người dùng. Dữ liệu tài chính chỉ có bốn mã và ba năm; các công thức đều dựa trên chỉ tiêu sẵn có. Câu tự nhiên chưa bao phủ hết lỗi chính tả, giọng vùng miền và cách diễn đạt. Soát trùng prompt chính xác không chứng minh được không có trùng ý với mọi tài liệu đã dùng để train. Vì vậy kết quả chỉ nên dùng để phát hiện hồi quy và so sánh phiên bản trong phạm vi nêu trên.
