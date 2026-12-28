"""Kiểm thử đăng nhập / đăng ký / phân quyền (MySQL thật)."""

from urllib.parse import unquote

import pytest

from conftest import login, sql_exec, sql_one, sql_scalar

GENERIC = "Tên đăng nhập hoặc mật khẩu không đúng."


@pytest.mark.parametrize(
    "username, expected",
    [("admin", "/admin/"), ("khachhang", "/menu"), ("nhanvien", "/"), ("thungan", "/")],
)
def test_dang_nhap_dung_chuyen_trang_theo_vai_tro(client, username, expected):
    resp = login(client, username)
    assert resp.status_code == 302
    assert resp.headers["Location"] == expected


def test_admin_vao_duoc_trang_admin(client):
    login(client, "admin")
    resp = client.get("/admin/", follow_redirects=True)
    assert resp.status_code == 200
    assert "Danh sách tồn kho".encode() in resp.data


def test_sai_mat_khau_ten_khong_ton_tai_tai_khoan_khoa_cung_thong_bao(client):
    r1 = login(client, "khachhang", "sai-mat-khau")
    r2 = login(client, "khong_ton_tai_abc", "bat-ky-123")
    sql_exec("UPDATE nguoidung SET active = 0 WHERE tenDangNhap = 'nhanvien'")
    r3 = login(client, "nhanvien")
    for resp in (r1, r2, r3):
        assert resp.status_code == 401
        assert GENERIC.encode() in resp.data
    for resp in (r1, r2, r3):
        assert "bị khóa".encode() not in resp.data
        assert "không tồn tại".encode() not in resp.data


def test_phien_dang_mo_mat_hieu_luc_khi_khoa_tai_khoan(client):
    login(client, "khachhang")
    assert client.get("/cart").status_code == 200
    sql_exec("UPDATE nguoidung SET active = 0 WHERE tenDangNhap = 'khachhang'")
    resp = client.get("/cart")
    assert resp.status_code == 302
    assert "/signin" in resp.headers["Location"]


@pytest.mark.parametrize(
    "username, url",
    [
        ("khachhang", "/admin/kho/"),
        ("nhanvien", "/admin/kho/"),
        ("thungan", "/admin/"),
        ("admin", "/cart"),
        ("nhanvien", "/cart"),
        ("khachhang", "/pos"),
    ],
)
def test_sai_vai_tro_bi_403(client, username, url):
    login(client, username)
    assert client.get(url).status_code == 403


@pytest.mark.parametrize("url", ["/cart", "/orders", "/admin/kho/", "/admin/kho/phieu-nhap/tao"])
def test_chua_dang_nhap_chuyen_ve_signin_kem_next(client, url):
    resp = client.get(url)
    assert resp.status_code == 302
    location = unquote(resp.headers["Location"])
    assert location.startswith("/signin")
    assert f"next={url}" in location


def test_next_noi_bo_duoc_dung(client):
    resp = login(client, "khachhang", next="/cart")
    assert resp.headers["Location"] == "/cart"


@pytest.mark.parametrize(
    "evil", ["https://evil.com", "//evil.com", "/\\evil.com", "http://localhost.evil.com/x", "javascript:alert(1)"]
)
def test_chan_open_redirect(client, evil):
    resp = login(client, "khachhang", next=evil)
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/menu"
    assert "evil" not in resp.headers["Location"]


def test_signin_get_khong_render_next_doc_hai(client):
    resp = client.get("/signin?next=https://evil.com")
    assert b"evil.com" not in resp.data


def test_signout_get_bi_405(client):
    login(client, "khachhang")
    assert client.get("/signout").status_code == 405


def test_signout_post_dang_xuat(client):
    login(client, "khachhang")
    resp = client.post("/signout")
    assert resp.status_code == 302
    assert client.get("/cart").status_code == 302


def test_da_dang_nhap_khong_vao_signin_signup(client):
    login(client, "khachhang")
    assert client.get("/signin").status_code == 302
    assert client.get("/signup").status_code == 302


def _signup(client, **overrides):
    data = {
        "tenDangNhap": "khachmoi",
        "email": "khachmoi@example.com",
        "soDienThoai": "0909123456",
        "matKhau": "MatKhau@2026",
        "xacNhanMatKhau": "MatKhau@2026",
    }
    data.update(overrides)
    return client.post("/signup", data=data)


def test_dang_ky_luon_la_khach_hang_ke_ca_gui_vai_tro_admin(client):
    resp = _signup(client, vaiTro="ADMIN", role="ADMIN")
    assert resp.status_code == 302
    row = sql_one("SELECT vaiTro, matKhau, active FROM nguoidung WHERE tenDangNhap = 'khachmoi'")
    assert row["vaiTro"] == "KHACH_HANG"
    assert row["active"] == 1


def test_mat_khau_luu_ban_bam(client):
    _signup(client)
    hashed = sql_scalar("SELECT matKhau FROM nguoidung WHERE tenDangNhap = 'khachmoi'")
    assert hashed != "MatKhau@2026"
    assert hashed.startswith("pbkdf2:sha256")
    seed_hash = sql_scalar("SELECT matKhau FROM nguoidung WHERE tenDangNhap = 'admin'")
    assert seed_hash.startswith("pbkdf2:sha256")


def test_dang_ky_xong_dang_nhap_duoc(client):
    _signup(client)
    resp = login(client, "khachmoi", "MatKhau@2026")
    assert resp.headers["Location"] == "/menu"


def test_dang_ky_trung_ten_dang_nhap(client):
    resp = _signup(client, tenDangNhap="khachhang", email="khac@example.com")
    assert resp.status_code == 400
    assert "Tên đăng nhập này đã được sử dụng".encode() in resp.data


def test_dang_ky_trung_ten_khong_phan_biet_hoa_thuong(client):
    resp = _signup(client, tenDangNhap="KhachHang", email="khac@example.com")
    assert resp.status_code == 400


def test_dang_ky_trung_email(client):
    resp = _signup(client, email="khachhang@cafezq.local")
    assert resp.status_code == 400
    assert "Email này đã được đăng ký".encode() in resp.data


def test_dang_ky_mat_khau_khong_khop(client):
    resp = _signup(client, xacNhanMatKhau="KhacHoanToan1")
    assert resp.status_code == 400
    assert "Mật khẩu nhập lại không khớp".encode() in resp.data
    assert sql_scalar("SELECT COUNT(*) FROM nguoidung WHERE tenDangNhap = 'khachmoi'") == 0


def test_dang_ky_mat_khau_ngan(client):
    resp = _signup(client, matKhau="1234567", xacNhanMatKhau="1234567")
    assert resp.status_code == 400
    assert "ít nhất 8 ký tự".encode() in resp.data


def test_security_headers(client):
    resp = client.get("/")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"


def test_trang_404_tieng_viet(client):
    resp = client.get("/khong-ton-tai")
    assert resp.status_code == 404
    assert "Không tìm thấy trang".encode() in resp.data
