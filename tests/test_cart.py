"""Kiểm thử Thực đơn, Giỏ hàng, Thanh toán giả lập và Đơn hàng khách trên MySQL thật."""

from decimal import Decimal

import pytest

from conftest import get_cart, login, mon_id, qd_id, sql_all, sql_exec, sql_one, sql_scalar, user_id


def test_menu_cong_khai_chi_hien_mon_active_va_tim_kiem(client):
    resp = client.get("/menu")
    assert resp.status_code == 200
    html = resp.data.decode("utf-8")
    assert "Matcha đá xay" in html
    assert "45,000đ" in html
    assert "Cà phê sữa" in html
    assert "25,000đ" in html

    sql_exec("UPDATE monan SET active = 0 WHERE tenMon = 'Cà phê đen đá'")
    html_after = client.get("/menu").data.decode("utf-8")
    assert "Cà phê đen đá" not in html_after

    html_search = client.get("/menu?q=matcha").data.decode("utf-8")
    assert "Matcha đá xay" in html_search
    assert "Cà phê sữa" not in html_search
    assert "Matcha đá xay" not in client.get("/menu?q=%25").data.decode("utf-8")


@pytest.mark.parametrize("role_user", ["admin", "nhanvien", "thungan"])
def test_chi_khach_hang_duoc_dung_gio_hang(client, role_user):
    login(client, role_user)
    ma_matcha = mon_id("Matcha đá xay")
    assert client.get("/cart").status_code == 403
    assert client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 1}).status_code == 403
    assert client.post("/cart/update", data={"maMon": ma_matcha, "action": "inc"}).status_code == 403
    assert client.post("/cart/remove", data={"maMon": ma_matcha}).status_code == 403
    assert client.post("/cart/clear").status_code == 403
    assert client.post("/cart/checkout").status_code == 403
    assert client.get("/orders").status_code == 403


def test_chua_dang_nhap_them_vao_gio_chuyen_signin(client):
    ma_matcha = mon_id("Matcha đá xay")
    resp = client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 1})
    assert resp.status_code == 302
    assert "/signin" in resp.headers["Location"]


def test_gio_hang_tinh_tien_dung_vi_du_figma_168000(khach_client):
    ma_matcha = mon_id("Matcha đá xay")
    ma_cf_sua = mon_id("Cà phê sữa")

    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 3})
    khach_client.post("/cart/add", data={"maMon": ma_cf_sua, "soLuong": 1})

    resp = khach_client.get("/cart")
    assert resp.status_code == 200
    html = resp.data.decode("utf-8")

    assert "135,000đ" in html
    assert "25,000đ" in html
    assert "160,000đ" in html
    assert "Phí phục vụ (5%)" in html
    assert "8,000đ" in html
    assert "168,000đ" in html
    assert "Thanh toán ngay" in html


def test_them_sua_so_luong_xoa_dong_xoa_het_va_gio_trong(khach_client):
    ma_matcha = mon_id("Matcha đá xay")
    ma_bac_xiu = mon_id("Bạc xỉu")

    empty_html = khach_client.get("/cart").data.decode("utf-8")
    assert "Giỏ hàng của bạn đang trống" in empty_html
    assert "Thanh toán ngay" not in empty_html

    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 1})
    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 1})
    khach_client.post("/cart/add", data={"maMon": ma_bac_xiu, "soLuong": 2})
    assert get_cart(khach_client) == {str(ma_matcha): 2, str(ma_bac_xiu): 2}

    khach_client.post("/cart/update", data={"maMon": ma_matcha, "action": "inc"})
    assert get_cart(khach_client)[str(ma_matcha)] == 3
    khach_client.post("/cart/update", data={"maMon": ma_matcha, "action": "dec"})
    assert get_cart(khach_client)[str(ma_matcha)] == 2

    khach_client.post("/cart/remove", data={"maMon": ma_bac_xiu})
    assert str(ma_bac_xiu) not in get_cart(khach_client)
    assert get_cart(khach_client)[str(ma_matcha)] == 2

    khach_client.post("/cart/clear")
    assert get_cart(khach_client) == {}


def test_gioi_han_so_luong_1_den_99(khach_client):
    ma_matcha = mon_id("Matcha đá xay")

    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 99})
    assert get_cart(khach_client)[str(ma_matcha)] == 99

    r_over = khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 1}, follow_redirects=True)
    assert "99" in r_over.data.decode("utf-8")
    assert get_cart(khach_client)[str(ma_matcha)] == 99

    khach_client.post("/cart/update", data={"maMon": ma_matcha, "action": "inc"})
    assert get_cart(khach_client)[str(ma_matcha)] == 99

    khach_client.post("/cart/update", data={"maMon": ma_matcha, "soLuong": 1})
    assert get_cart(khach_client)[str(ma_matcha)] == 1
    khach_client.post("/cart/update", data={"maMon": ma_matcha, "action": "dec"})
    assert get_cart(khach_client)[str(ma_matcha)] == 1


def test_gioi_han_so_loai_mon_theo_quydinh_dong(khach_client):
    dm = sql_scalar("SELECT MIN(maDM) FROM danhmuc")
    sql_exec("INSERT INTO monan (tenMon, donViTinh, gia, maDM) VALUES ('Món Thêm 10', 'Ly', 20000, :dm)", dm=dm)
    sql_exec("INSERT INTO monan (tenMon, donViTinh, gia, maDM) VALUES ('Món Thêm 11', 'Ly', 22000, :dm)", dm=dm)

    all_ids = [r["maMon"] for r in sql_all("SELECT maMon FROM monan WHERE active = 1 ORDER BY maMon")]
    assert len(all_ids) == 11

    for m_id in all_ids[:10]:
        khach_client.post("/cart/add", data={"maMon": m_id, "soLuong": 1})
    assert len(get_cart(khach_client)) == 10

    r11 = khach_client.post("/cart/add", data={"maMon": all_ids[10], "soLuong": 1}, follow_redirects=True)
    assert "Mỗi đơn chỉ được tối đa 10 món" in r11.data.decode("utf-8")
    assert len(get_cart(khach_client)) == 10

    khach_client.post("/cart/clear")
    sql_exec("UPDATE quydinh SET soMonToiDa = 2")
    khach_client.post("/cart/add", data={"maMon": all_ids[0], "soLuong": 1})
    khach_client.post("/cart/add", data={"maMon": all_ids[1], "soLuong": 1})
    r3 = khach_client.post("/cart/add", data={"maMon": all_ids[2], "soLuong": 1}, follow_redirects=True)
    assert "Mỗi đơn chỉ được tối đa 2 món" in r3.data.decode("utf-8")
    assert len(get_cart(khach_client)) == 2


def test_mon_an_bi_an_khong_them_duoc_va_tu_bi_loai_khoi_gio(khach_client):
    ma_matcha = mon_id("Matcha đá xay")
    ma_cf_sua = mon_id("Cà phê sữa")

    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 1})
    khach_client.post("/cart/add", data={"maMon": ma_cf_sua, "soLuong": 2})

    sql_exec("UPDATE monan SET active = 0 WHERE maMon = :m", m=ma_cf_sua)

    r_add_hidden = khach_client.post("/cart/add", data={"maMon": ma_cf_sua, "soLuong": 1}, follow_redirects=True)
    assert "ngừng phục vụ" in r_add_hidden.data.decode("utf-8")

    r_cart = khach_client.get("/cart")
    cart_html = r_cart.data.decode("utf-8")
    assert "Cà phê sữa" in cart_html
    assert "tự động bỏ khỏi giỏ hàng" in cart_html
    assert get_cart(khach_client) == {str(ma_matcha): 1}


def test_khong_gia_mao_duoc_gia_tu_client(khach_client):
    ma_matcha = mon_id("Matcha đá xay")

    khach_client.post(
        "/cart/add",
        data={"maMon": ma_matcha, "soLuong": 2, "gia": "1", "donGia": "1", "price": "1"},
    )
    r_checkout = khach_client.post(
        "/cart/checkout",
        data={"gia": "1", "donGia": "1", "tongTien": "2"},
    )
    assert r_checkout.status_code == 302

    hd = sql_one("SELECT maHD, phiPhucVu FROM hoadon ORDER BY maHD DESC LIMIT 1")
    ct = sql_one("SELECT soLuong, donGia FROM chitiethoadon WHERE maHD = :h", h=hd["maHD"])
    assert Decimal(str(ct["donGia"])) == Decimal("45000.00")
    assert ct["soLuong"] == 2


def test_thanh_toan_online_chot_gia_va_co_lap_don_giua_cac_khach(khach_client, client):
    ma_matcha = mon_id("Matcha đá xay")
    ma_cf_sua = mon_id("Cà phê sữa")
    ma_kh_a = user_id("khachhang")
    ma_qd_hien_hanh = qd_id()

    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 3})
    khach_client.post("/cart/add", data={"maMon": ma_cf_sua, "soLuong": 1})

    r_pay = khach_client.post("/cart/checkout")
    assert r_pay.status_code == 302
    assert "/orders/" in r_pay.headers["Location"]

    assert get_cart(khach_client) == {}

    khach_client.post("/cart/checkout")
    assert sql_scalar("SELECT COUNT(*) FROM hoadon") == 1

    hd = sql_one("SELECT * FROM hoadon ORDER BY maHD DESC LIMIT 1")
    assert hd["kenhBan"] == "ONLINE"
    assert hd["trangThai"] == "DA_THANH_TOAN"
    assert hd["maNV"] is None
    assert hd["maThuNgan"] is None
    assert hd["maKH"] == ma_kh_a
    assert hd["maQD"] == ma_qd_hien_hanh
    assert Decimal(str(hd["phiPhucVu"])) == Decimal("5.00")

    r_detail = khach_client.get(r_pay.headers["Location"])
    assert r_detail.status_code == 200
    detail_html = r_detail.data.decode("utf-8")
    assert "Đặt món thành công" in detail_html
    assert "168,000đ" in detail_html

    sql_exec("UPDATE monan SET gia = 99000 WHERE maMon = :m", m=ma_matcha)
    r_detail_after = khach_client.get(f"/orders/{hd['maHD']}")
    html_after = r_detail_after.data.decode("utf-8")
    assert "45,000đ" in html_after
    assert "168,000đ" in html_after
    assert "99,000đ" not in html_after

    khach_client.post("/signout")
    client.post(
        "/signup",
        data={
            "tenDangNhap": "khach_b",
            "email": "khachb@example.com",
            "matKhau": "KhachB@123",
            "xacNhanMatKhau": "KhachB@123",
        },
    )
    login(client, "khach_b", "KhachB@123")
    assert client.get(f"/orders/{hd['maHD']}").status_code == 404
    orders_b_html = client.get("/orders").data.decode("utf-8")
    assert f"#{hd['maHD']}" not in orders_b_html


def test_hinh_anh_san_pham_hien_thi_tren_menu_va_gio_hang(khach_client):
    menu_html = khach_client.get("/menu").data.decode("utf-8")
    assert "https://images.unsplash.com/photo-" in menu_html
    assert "menu-thumb-img" in menu_html

    ma_matcha = mon_id("Matcha đá xay")
    khach_client.post("/cart/add", data={"maMon": ma_matcha, "soLuong": 2})
    cart_html = khach_client.get("/cart").data.decode("utf-8")
    assert "cart-thumb-img" in cart_html
    assert "https://images.unsplash.com/photo-" in cart_html


def test_luong_pos_nhan_vien_thu_ngan_va_thong_ke(client):
    ma_cf_sua = mon_id("Cà phê sữa")
    ma_tiramisu = mon_id("Bánh Tiramisu")

    # 1. Nhân viên lập đơn tại quán qua POS
    login(client, "nhanvien")
    assert client.get("/pos").status_code == 200
    r_pos = client.post(
        "/api/pos/orders",
        json={"items": [{"maMon": ma_cf_sua, "soLuong": 2}, {"maMon": ma_tiramisu, "soLuong": 1}]},
    )
    assert r_pos.status_code == 201
    body = r_pos.get_json()
    assert body["ok"] is True
    ma_hd = body["maHD"]
    # (25000*2 + 39000) * 1.05 = 89000 + 4450 = 93450
    assert body["tongThanhToan"] == 93450
    client.post("/signout")

    # 2. Thu ngân xác nhận thanh toán đơn tại quán
    login(client, "thungan")
    assert client.get("/cashier").status_code == 200
    r_pay = client.post(f"/cashier/{ma_hd}/pay", data={"phuongThuc": "cash"}, follow_redirects=True)
    assert r_pay.status_code == 200
    assert "Đã xác nhận thanh toán hóa đơn" in r_pay.data.decode("utf-8")
    row = sql_one("SELECT trangThai, maThuNgan FROM hoadon WHERE maHD = :h", h=ma_hd)
    assert row["trangThai"] == "DA_THANH_TOAN"
    assert row["maThuNgan"] == user_id("thungan")
    client.post("/signout")

    # 3. Admin xem báo cáo thống kê doanh thu
    login(client, "admin")
    r_stats = client.get("/admin/thong-ke")
    assert r_stats.status_code == 200
    stats_html = r_stats.data.decode("utf-8")
    assert "93,450đ" in stats_html
    assert "Cà phê sữa" in stats_html

