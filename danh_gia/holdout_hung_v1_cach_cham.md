# Benchmark VN-BCTC Holdout Hưng v1

## Tệp

- `holdout_hung_v1_questions.json`: câu hỏi đầu vào. Đưa phần `questions` cho mô hình; với câu đa lượt, gửi tuần tự theo `conversation_id` và giữ nguyên lịch sử hội thoại trong cùng phiên.
- `holdout_hung_v1_answer_key.json`: đáp án chuẩn, đầu vào tính toán và công thức. **Không đưa tệp này vào prompt, few-shot hoặc fine-tuning.**
- `cham_holdout.py`: scorer offline.
- `holdout_hung_v1_predictions_template.jsonl`: khung để ghi kết quả mô hình.
- `holdout_hung_v1_protocol.md`: quy trình chạy, chỉ số, dung sai và giới hạn kết luận.

## Định dạng dự đoán

Mỗi dòng JSONL ứng với một ID câu hỏi. Trường `ket_qua` chứa kết quả đã chuẩn hóa theo `ket_qua_chuan` trong answer key. Có thể kèm câu trả lời tự nhiên ở trường `cau_tra_loi`; scorer không chấm văn phong hay giải thích. Có thể ghi `latency_ms` để tính p50/p95.

```json
{"id":"H001","trang_thai":"tra_loi","ket_qua":{"ma":"MWG","nam":2024,"chi_tieu":"doanh_thu_thuan","gia_tri_dong":123,"don_vi_hien_thi":"ty_dong","gia_tri_hien_thi":123.0},"cau_tra_loi":"...","latency_ms":120.5}
```

Không dùng con số trong ví dụ trên làm đáp án thật. Khi chấm thực tế, điền giá trị mô hình trả về. Với câu cần hỏi lại hoặc ngoài phạm vi, đặt `trang_thai` tương ứng (`can_hoi_lai` / `ngoai_pham_vi`) và `ket_qua` chứa trường cấu trúc liên quan, ví dụ `{"trang_thai":"ngoai_pham_vi","khong_tao_so_lieu":true}`.

## Chạy

Từ thư mục gốc repo:

```powershell
python danh_gia/cham_holdout.py --template-out danh_gia/ket_qua_model.jsonl
```

Điền `ket_qua_model.jsonl`, sau đó:

```powershell
python danh_gia/cham_holdout.py --predictions danh_gia/ket_qua_model.jsonl
```

Mặc định scorer ghi `danh_gia/ket_qua_holdout_hung_v1.json` và `.csv`. Đổi nơi lưu bằng `--out-prefix`. Dùng `--abs-tol` và `--rel-tol` để thay dung sai số thập phân.

## Chỉ số

- **Exact match:** phần trăm câu khớp trạng thái và toàn bộ trường đáp án được chấm.
- **Status accuracy:** phần trăm phân loại đúng trả lời / hỏi lại / ngoài phạm vi.
- **Field accuracy:** tỷ lệ trường đáp án đúng, để xem lỗi một phần.
- **Coverage / exact trên câu đã trả lời:** giúp thấy trường hợp mô hình đạt điểm bằng cách từ chối quá nhiều.
- **Abstention precision/recall/F1:** chấm quyết định trả lời hay từ chối; status accuracy vẫn tách `can_hoi_lai` và `ngoai_pham_vi`.
- **Wilson 95% CI:** đi kèm exact match và status accuracy để thể hiện độ bất định của mẫu nhỏ.
- Báo cáo tách theo độ khó, nhóm công thức, lượt hội thoại và từng hội thoại. Một hội thoại được tính hoàn thành khi tất cả lượt đều exact match.
- Tiền `_dong` so khớp trong sai số nửa đồng. Số thập phân dùng dung sai mặc định tuyệt đối `1e-4` và tương đối `1e-6`. Chuỗi/mã/đơn vị so khớp chính xác sau khi bỏ khoảng trắng đầu cuối và không phân biệt hoa thường.

Scorer đánh giá **đầu ra cấu trúc và số học**; nó không chứng minh câu giải thích tự nhiên đúng, không chấm mã Pandas (PA) hay nguồn trang PDF. Xem protocol để chạy nhất quán và diễn giải giới hạn benchmark. Giữ cùng một phiên bản dữ liệu và cấu hình mô hình khi so sánh các lần chạy. Không trộn câu hỏi holdout vào tập huấn luyện sau khi xem kết quả.
