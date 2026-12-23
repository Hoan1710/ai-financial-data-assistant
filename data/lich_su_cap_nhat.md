# Nhật ký Phiên bản Dữ liệu & Kiểm chứng SHA-256 (`data/`)

| Phiên bản | Phạm vi | Số ô hợp lệ | Kiểm chứng kế toán | Ghi chú |
|---|---|---:|---|---|
| `MINH_HOA_v1` / `MINH_HOA_v2` | Công ty A minh họa (`2024–2025`, 4 chỉ tiêu) | 8 | Đối chứng công thức tăng trưởng (+20%), biên giảm (−5 đpt), lãi dương/tiền âm | Chỉ dùng cho kiểm thử hồi quy, không trộn dữ liệu thật |
| `v1` | `MWG`, `FRT`, `PNJ`, `DGW` · `2023–2025` · 4 chỉ tiêu (BCKQKD & BCLCTT) | 48 | 48/48 ô hợp lệ + 48 dòng nguồn PDF | Baseline `M0` |
| `v2` | `MWG`, `FRT`, `PNJ`, `DGW` · `2023–2025` · 8 chỉ tiêu (+ 4 chỉ tiêu CĐKT: `tong_tai_san`, `no_phai_tra`, `von_chu_so_huu`, `hang_ton_kho`) | 96 | **12/12 cặp mã–năm thỏa tuyệt đối `tong_tai_san == no_phai_tra + von_chu_so_huu` (lệch 0 đồng)**, `tong_tai_san > 0`, `hang_ton_kho >= 0` | Chuẩn hóa `don_vi_chuan = dong`, bổ sung cột `tep_pdf_cuc_bo` |

## Bảng mã băm SHA-256 (tái lập đầu vào)

| Tệp | SHA-256 |
|---|---|
| `data/danh_muc.csv` | `2d8dc1df21c713c818d4ffa22e585f20e14d91fd408f9762e547049c57b13f36` |
| `data/v1/so_lieu.csv` | `80e91086fd59cb7e4dcbef43217fac198a1e13d1cd3d02ffd85cfc695825e4dc` |
| `data/v1/nguon.csv` | `baebfc46641c78705597849485851e60ae00d37dd78ec3891ab1846f9c2968b0` |
| `data/v2/so_lieu.csv` | `48651e869b79baa41dc269d5cf5774b00a17803fea4ddc0d6526b74549fdad7d` |
| `data/v2/nguon.csv` | `f7d788757ddad728f74e566892d2be663fd49de1e0087a030263a89b6fb8a450` |
