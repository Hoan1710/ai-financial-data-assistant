"""Công thức dùng chung. Số tiền tính bằng đồng, tỷ lệ tính bằng phần trăm."""


def tang_truong(gia_tri_goc, gia_tri_sau):
    chenh_lech = gia_tri_sau - gia_tri_goc
    ty_le = None
    ghi_chu = ""
    if gia_tri_goc > 0:
        ty_le = chenh_lech / gia_tri_goc * 100
    else:
        ghi_chu = "Năm gốc bằng 0 hoặc âm, chỉ trả chênh lệch bằng tiền."
    return chenh_lech, ty_le, ghi_chu


def ty_le_lai_gop(doanh_thu, lai_gop):
    if doanh_thu <= 0:
        return None
    return lai_gop / doanh_thu * 100
