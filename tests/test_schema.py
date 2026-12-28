"""Kiểm thử CHECK và TRIGGER/STORED PROCEDURE của schema.sql trên MySQL thật."""

import pytest
from sqlalchemy.exc import DBAPIError

from conftest import mon_id, nl_id, qd_id, sql_exec, sql_scalar, user_id

pytestmark = pytest.mark.usefixtures("clean_db")


def _insert_hoadon(kenh="TAI_QUAN", trang_thai="NHAP", ma_nv=None, ma_tn=None, ma_kh=None, ma_qd=None, phi=5):
    sql_exec(
        "INSERT INTO hoadon (kenhBan, trangThai, phiPhucVu, maQD, maNV, maThuNgan, maKH) "
        "VALUES (:k, :t, :p, :qd, :nv, :tn, :kh)",
        k=kenh, t=trang_thai, p=phi, qd=ma_qd, nv=ma_nv, tn=ma_tn, kh=ma_kh,
    )
    return sql_scalar("SELECT MAX(maHD) FROM hoadon")


def _add_mon(ten, gia=10000):
    dm = sql_scalar("SELECT MIN(maDM) FROM danhmuc")
    sql_exec(
        "INSERT INTO monan (tenMon, donViTinh, gia, maDM) VALUES (:t, 'Ly', :g, :dm)",
        t=ten, g=gia, dm=dm,
    )
    return mon_id(ten)


def _ensure_mon_count(n):
    ids = [r for r in [sql_scalar("SELECT maMon FROM monan ORDER BY maMon LIMIT 1 OFFSET :o", o=i) for i in range(n)] if r]
    i = 0
    while len(ids) < n:
        ids.append(_add_mon(f"Món test {i}"))
        i += 1
    return ids


def _add_ct(ma_hd, ma_mon, sl=1, gia=10000):
    sql_exec(
        "INSERT INTO chitiethoadon (maHD, maMon, soLuong, donGia) VALUES (:hd, :m, :sl, :g)",
        hd=ma_hd, m=ma_mon, sl=sl, g=gia,
    )


def test_check_quydinh_phi_phuc_vu():
    sql_exec("INSERT INTO quydinh (phiPhucVu, soMonToiDa) VALUES (0, 1)")
    sql_exec("INSERT INTO quydinh (phiPhucVu, soMonToiDa) VALUES (100, 10)")
    for bad in (-1, 100.01):
        with pytest.raises(DBAPIError):
            sql_exec("INSERT INTO quydinh (phiPhucVu, soMonToiDa) VALUES (:p, 10)", p=bad)


def test_check_quydinh_mac_dinh_5():
    sql_exec("INSERT INTO quydinh () VALUES ()")
    row = sql_scalar("SELECT phiPhucVu FROM quydinh ORDER BY maQD DESC LIMIT 1")
    assert float(row) == 5.0


def test_check_quydinh_so_mon_toi_da():
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO quydinh (phiPhucVu, soMonToiDa) VALUES (5, 0)")


def test_check_hoadon_phi_phuc_vu():
    kh = user_id("khachhang")
    _insert_hoadon(kenh="ONLINE", ma_kh=kh, phi=0)
    for bad in (-0.5, 101):
        with pytest.raises(DBAPIError):
            _insert_hoadon(kenh="ONLINE", ma_kh=kh, phi=bad)


def test_check_monan_gia_duong_va_ten_unique():
    _add_mon("Món hợp lệ", 1)
    with pytest.raises(DBAPIError):
        _add_mon("Món giá 0", 0)
    with pytest.raises(DBAPIError):
        _add_mon("Món giá âm", -1000)
    with pytest.raises(DBAPIError):
        _add_mon("Cà phê sữa", 30000)


def test_monan_active_mac_dinh_1():
    m = _add_mon("Món mặc định")
    assert sql_scalar("SELECT active FROM monan WHERE maMon = :m", m=m) == 1


def test_check_chitiethoadon_so_luong_va_don_gia():
    hd = _insert_hoadon(kenh="ONLINE", ma_kh=user_id("khachhang"))
    m1, m2, m3 = _ensure_mon_count(3)
    _add_ct(hd, m1, sl=1, gia=0)
    with pytest.raises(DBAPIError):
        _add_ct(hd, m2, sl=0)
    with pytest.raises(DBAPIError):
        _add_ct(hd, m2, sl=-1)
    with pytest.raises(DBAPIError):
        _add_ct(hd, m3, sl=1, gia=-1)


def test_check_nguyenlieu_ton_kho_va_ten_unique():
    sql_exec("INSERT INTO nguyenlieu (tenNL, donVi, soLuongTon, mucTonToiThieu) VALUES ('NL A', 'kg', 0, 0)")
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO nguyenlieu (tenNL, donVi, soLuongTon) VALUES ('NL B', 'kg', -0.001)")
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO nguyenlieu (tenNL, donVi, mucTonToiThieu) VALUES ('NL C', 'kg', -1)")
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO nguyenlieu (tenNL, donVi) VALUES ('Hạt Cafe Robusta', 'kg')")
    with pytest.raises(DBAPIError):
        sql_exec("UPDATE nguyenlieu SET soLuongTon = -1 WHERE tenNL = 'NL A'")


def _insert_phieu(ma_nguoi_lap):
    sql_exec("INSERT INTO phieunhapkho (maNguoiLap) VALUES (:u)", u=ma_nguoi_lap)
    return sql_scalar("SELECT MAX(maPhieu) FROM phieunhapkho")


def test_check_chitietphieunhap():
    pn = _insert_phieu(user_id("admin"))
    robusta, arabica, sua = nl_id("Hạt Cafe Robusta"), nl_id("Hạt Cafe Arabica"), nl_id("Sữa Đặc Ngôi Sao")
    sql_exec("INSERT INTO chitietphieunhap (maPhieu, maNL, soLuong, donViNhap) VALUES (:p, :n, 1.5, 'kg')", p=pn, n=robusta)
    assert float(sql_scalar("SELECT donGiaNhap FROM chitietphieunhap WHERE maPhieu = :p", p=pn)) == 0.0
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO chitietphieunhap (maPhieu, maNL, soLuong, donViNhap) VALUES (:p, :n, 0, 'kg')", p=pn, n=arabica)
    with pytest.raises(DBAPIError):
        sql_exec(
            "INSERT INTO chitietphieunhap (maPhieu, maNL, soLuong, donGiaNhap, donViNhap) VALUES (:p, :n, 1, -1, 'Lon')",
            p=pn, n=sua,
        )


def test_don_online_khong_co_nhan_vien_hop_le():
    hd = _insert_hoadon(kenh="ONLINE", trang_thai="DA_THANH_TOAN", ma_kh=user_id("khachhang"))
    assert sql_scalar("SELECT maNV FROM hoadon WHERE maHD = :h", h=hd) is None


def test_don_tai_quan_bat_buoc_co_nhan_vien():
    with pytest.raises(DBAPIError, match="maNV"):
        _insert_hoadon(kenh="TAI_QUAN")
    _insert_hoadon(kenh="TAI_QUAN", ma_nv=user_id("nhanvien"))


def test_kenh_ban_mac_dinh_tai_quan():
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO hoadon (phiPhucVu) VALUES (5)")
    sql_exec("INSERT INTO hoadon (phiPhucVu, maNV) VALUES (5, :nv)", nv=user_id("nhanvien"))
    row = sql_scalar("SELECT kenhBan FROM hoadon ORDER BY maHD DESC LIMIT 1")
    assert row == "TAI_QUAN"
    assert sql_scalar("SELECT trangThai FROM hoadon ORDER BY maHD DESC LIMIT 1") == "NHAP"


@pytest.mark.parametrize("wrong", ["khachhang", "thungan", "admin"])
def test_ma_nv_phai_la_nhan_vien(wrong):
    with pytest.raises(DBAPIError, match="NHAN_VIEN"):
        _insert_hoadon(kenh="TAI_QUAN", ma_nv=user_id(wrong))


@pytest.mark.parametrize("wrong", ["nhanvien", "khachhang", "admin"])
def test_ma_thu_ngan_phai_la_thu_ngan(wrong):
    with pytest.raises(DBAPIError, match="THU_NGAN"):
        _insert_hoadon(kenh="TAI_QUAN", ma_nv=user_id("nhanvien"), ma_tn=user_id(wrong))


def test_ma_thu_ngan_hop_le():
    _insert_hoadon(kenh="TAI_QUAN", trang_thai="DA_THANH_TOAN", ma_nv=user_id("nhanvien"), ma_tn=user_id("thungan"))


@pytest.mark.parametrize("wrong", ["nhanvien", "thungan", "admin"])
def test_ma_kh_phai_la_khach_hang(wrong):
    with pytest.raises(DBAPIError, match="KHACH_HANG"):
        _insert_hoadon(kenh="ONLINE", ma_kh=user_id(wrong))


def test_tai_quan_da_thanh_toan_bat_buoc_thu_ngan_khi_insert():
    with pytest.raises(DBAPIError, match="maThuNgan"):
        _insert_hoadon(kenh="TAI_QUAN", trang_thai="DA_THANH_TOAN", ma_nv=user_id("nhanvien"))


def test_tai_quan_chuyen_da_thanh_toan_bat_buoc_thu_ngan_khi_update():
    hd = _insert_hoadon(kenh="TAI_QUAN", trang_thai="CHO_THANH_TOAN", ma_nv=user_id("nhanvien"))
    with pytest.raises(DBAPIError, match="maThuNgan"):
        sql_exec("UPDATE hoadon SET trangThai = 'DA_THANH_TOAN' WHERE maHD = :h", h=hd)
    sql_exec("UPDATE hoadon SET trangThai = 'DA_THANH_TOAN', maThuNgan = :tn WHERE maHD = :h", tn=user_id("thungan"), h=hd)
    assert sql_scalar("SELECT trangThai FROM hoadon WHERE maHD = :h", h=hd) == "DA_THANH_TOAN"


def test_update_ma_nv_sai_vai_tro_bi_chan():
    hd = _insert_hoadon(kenh="TAI_QUAN", ma_nv=user_id("nhanvien"))
    with pytest.raises(DBAPIError):
        sql_exec("UPDATE hoadon SET maNV = :x WHERE maHD = :h", x=user_id("khachhang"), h=hd)


def test_toi_da_10_mon_theo_quy_dinh():
    hd = _insert_hoadon(kenh="ONLINE", ma_kh=user_id("khachhang"), ma_qd=qd_id())
    ids = _ensure_mon_count(11)
    for m in ids[:10]:
        _add_ct(hd, m)
    assert sql_scalar("SELECT COUNT(*) FROM chitiethoadon WHERE maHD = :h", h=hd) == 10
    with pytest.raises(DBAPIError):
        _add_ct(hd, ids[10])
    assert sql_scalar("SELECT COUNT(*) FROM chitiethoadon WHERE maHD = :h", h=hd) == 10


def test_toi_da_mac_dinh_10_khi_khong_gan_quy_dinh():
    hd = _insert_hoadon(kenh="ONLINE", ma_kh=user_id("khachhang"), ma_qd=None)
    ids = _ensure_mon_count(11)
    for m in ids[:10]:
        _add_ct(hd, m)
    with pytest.raises(DBAPIError):
        _add_ct(hd, ids[10])


def test_toi_da_theo_so_mon_cua_quy_dinh_khac():
    sql_exec("INSERT INTO quydinh (phiPhucVu, soMonToiDa) VALUES (5, 3)")
    hd = _insert_hoadon(kenh="ONLINE", ma_kh=user_id("khachhang"), ma_qd=qd_id())
    ids = _ensure_mon_count(4)
    for m in ids[:3]:
        _add_ct(hd, m)
    with pytest.raises(DBAPIError):
        _add_ct(hd, ids[3])


@pytest.mark.parametrize("wrong", ["nhanvien", "thungan", "khachhang"])
def test_nguoi_lap_phieu_phai_la_admin(wrong):
    with pytest.raises(DBAPIError, match="ADMIN"):
        _insert_phieu(user_id(wrong))


def test_nguoi_lap_phieu_admin_hop_le_va_update_sai_bi_chan():
    pn = _insert_phieu(user_id("admin"))
    assert pn is not None
    with pytest.raises(DBAPIError, match="ADMIN"):
        sql_exec("UPDATE phieunhapkho SET maNguoiLap = :u WHERE maPhieu = :p", u=user_id("nhanvien"), p=pn)


def test_phieu_nhap_ma_nguoi_lap_not_null():
    with pytest.raises(DBAPIError):
        sql_exec("INSERT INTO phieunhapkho (maNguoiLap) VALUES (NULL)")
