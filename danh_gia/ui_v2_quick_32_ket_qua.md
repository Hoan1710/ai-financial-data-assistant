# Kết quả chạy UI v2 Quick Regression (32 câu)

## Snapshot và cấu hình

- Commit code chạy: `ee9ff22ba501b4254f3268b539d6dcf8a3c8b2ab`.
- `HEAD` và remote-tracking ref `origin/main` trong máy cùng trỏ tới commit trên. Lần `git fetch origin` gần nhất lỗi DNS (`Could not resolve host: github.com`), nên chưa xác minh được commit này có còn là `main` mới nhất trên GitHub hay không.
- Dữ liệu: `data/v2`, 96 ô; SHA-256 `48651e869b79baa41dc269d5cf5774b00a17803fea4ddc0d6526b74549fdad7d`.
- Chế độ chạy: `rule` (M0), seed `42`.
- Không có Ollama đang nghe ở `127.0.0.1:11434`; không có Gemini/Google API key trong environment. Vì vậy chưa chạy QLoRA/Hybrid/LLM API.

## Kết quả

| Chỉ số | Rule (M0) | QLoRA Local (M4) |
|---|---:|---:|
| Câu | 32 | 32 |
| Program Accuracy | 56,25% | 56,25% |
| Execution Accuracy | 56,25% | 56,25% |
| Hallucination rate | N/A cho M0 | 3,12% (1/32) |
| Abstention F1 | 0,5000 | 0,6667 |
| Runtime errors | 0 | 0 |
| Latency p50 / p95 | 0,72 / 19,62 ms | 5.883,38 / 17.946,60 ms |

EA theo nhóm:

| Nhóm | Rule | QLoRA |
|---|---:|---:|
| Tra cứu | 4/4 | 4/4 |
| Tăng trưởng | 3/3 | 0/3 |
| Lọc điều kiện | 3/4 | 3/4 |
| Xếp hạng | 1/2 | 2/2 |
| Tỷ số v2 | 0/2 | 1/2 |
| Đa lượt | 1/6 | 1/6 |
| Robustness v2 | 1/5 | 2/5 |
| Abstention | 5/6 | 5/6 |

QLoRA giữ nguyên EA tổng thể nhưng đổi nhóm câu đúng: làm tốt hơn ở xếp hạng (`2/2` so với `1/2`), tỷ số v2 (`1/2` so với `0/2`) và robustness (`2/5` so với `1/5`); mất cả ba câu tăng trưởng mà M0 trả đúng. Đa lượt vẫn chỉ đúng `1/6`.

Lỗi an toàn nổi bật là `UQ023`: người dùng hỏi nợ phải trả MWG nhưng không nêu năm. QLoRA tự chọn năm 2024, trả trạng thái `tra_loi` cùng trường `ty_trong_no_phai_tra_pct = 496,82`; đáp án cần hỏi lại năm. Đây là một trong 32 dự đoán bị đánh dấu hallucinated. QLoRA cũng hỏi lại ở một số lượt tiếp nối mà ngữ cảnh đã đủ (`UQ017`, `UQ018`, `UQ020`, `UQ021`). Ca FRT LNST có năm gốc âm ở `UQ008` vẫn trả đúng chênh lệch tiền và không tính phần trăm.

## Tệp tái lập

- Suite: `danh_gia/ui_v2_quick_32_golden.json`
- CSV tổng hợp: `danh_gia/ui_v2_quick_32_rule.csv`
- Log từng câu: `danh_gia/logs/ui_v2_quick_rule/vn_bctc_rule_preds.jsonl`
- CSV so sánh rule/QLoRA: `danh_gia/ui_v2_quick_32_rule_qlora.csv`
- Log từng câu của lần chạy so sánh: `danh_gia/logs/ui_v2_quick_rule_qlora/`

Lệnh chạy:

```powershell
python scripts/run_eval.py --suite vn_bctc --modes rule --seed 42 --golden-file danh_gia/ui_v2_quick_32_golden.json --log-dir danh_gia/logs/ui_v2_quick_rule --out danh_gia/ui_v2_quick_32_rule.csv
```

Lệnh so sánh hai mode đã chạy:

```powershell
python scripts/run_eval.py --suite vn_bctc --modes rule,qlora_local --seed 42 --golden-file danh_gia/ui_v2_quick_32_golden.json --log-dir danh_gia/logs/ui_v2_quick_rule_qlora --out danh_gia/ui_v2_quick_32_rule_qlora.csv
```

Suite này là regression/smoke suite từ bộ câu hỏi người dùng cung cấp. Có câu trùng với `danh_gia/golden_test_100.json`, nên không dùng kết quả này như bằng chứng holdout độc lập hoặc đánh giá generalization.
