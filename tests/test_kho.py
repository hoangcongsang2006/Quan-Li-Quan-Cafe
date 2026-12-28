"""Kiểm thử Quản lý tồn kho & Phiếu nhập kho (/admin/kho) trên MySQL thật."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from conftest import login, nl_id, sql_one, sql_scalar, user_id


@pytest.mark.parametrize("role_user", ["khachhang", "nhanvien", "thungan"])
def test_phan_quyen_kho_cac_vai_tro_khac_bi_403(client, role_user):
    login(client, role_user)
    ma_robusta = nl_id("Hạt Cafe Robusta")
    assert client.get("/admin/kho").status_code == 403
    assert client.get("/admin/kho/").status_code == 403
    assert client.get("/admin/kho/phieu-nhap/tao").status_code == 403
    assert client.post(
        f"/admin/kho/{ma_robusta}/sua",
        data={"tenNL": "Hack", "donVi": "kg", "soLuongTon": "1", "mucTonToiThieu": "1"},
    ).status_code == 403
    assert client.post(f"/admin/kho/{ma_robusta}/xoa").status_code == 403
    assert client.post(
        "/admin/kho/nguyen-lieu/tao",
        json={"tenNL": "NL Mới", "donVi": "kg", "mucTonToiThieu": "5"},
    ).status_code == 403
    assert client.post(
        "/admin/kho/phieu-nhap/tao",
        data={"lines-0-maNL": str(ma_robusta), "lines-0-soLuong": "2"},
    ).status_code == 403


def test_danh_sach_ton_kho_va_nguong_canh_bao(admin_client):
    resp = admin_client.get("/admin/kho")
    assert resp.status_code == 200
    html = resp.data.decode("utf-8")
    assert "Bột Cacao Nguyên Chất" in html
    assert "Sắp hết hàng" in html
    assert "Có <strong>1</strong> nguyên liệu sắp hết hàng" in html

    ma_cacao = nl_id("Bột Cacao Nguyên Chất")
    r_update = admin_client.post(
        f"/admin/kho/{ma_cacao}/sua",
        data={
            "tenNL": "Bột Cacao Nguyên Chất",
            "donVi": "kg",
            "soLuongTon": "8",
            "mucTonToiThieu": "8",
        },
        follow_redirects=True,
    )
    assert r_update.status_code == 200
    html_equal = r_update.data.decode("utf-8")
    assert "Sắp hết hàng" not in html_equal
    assert "nguyên liệu sắp hết hàng" not in html_equal

    r_low = admin_client.post(
        f"/admin/kho/{ma_cacao}/sua",
        data={
            "tenNL": "Bột Cacao Nguyên Chất",
            "donVi": "kg",
            "soLuongTon": "7.999",
            "mucTonToiThieu": "8",
        },
        follow_redirects=True,
    )
    assert "Sắp hết hàng" in r_low.data.decode("utf-8")


def test_tim_kiem_kho_khong_phan_biet_hoa_thuong_va_escape_like(admin_client):
    r1 = admin_client.get("/admin/kho?q=robusta")
    assert "Hạt Cafe Robusta" in r1.data.decode("utf-8")
    assert "Syrup Đào" not in r1.data.decode("utf-8")

    r2 = admin_client.get("/admin/kho?q=ROBUSTA")
    assert "Hạt Cafe Robusta" in r2.data.decode("utf-8")

    r_pct = admin_client.get("/admin/kho?q=%25")
    assert "Không tìm thấy nguyên liệu nào" in r_pct.data.decode("utf-8")

    r_under = admin_client.get("/admin/kho?q=_")
    assert "Không tìm thấy nguyên liệu nào" in r_under.data.decode("utf-8")

    admin_client.post(
        "/admin/kho/nguyen-lieu/tao",
        json={"tenNL": "Sữa_Tươi 100%", "donVi": "Hộp", "mucTonToiThieu": "2"},
    )
    r_exact_pct = admin_client.get("/admin/kho?q=100%25")
    text_pct = r_exact_pct.data.decode("utf-8")
    assert "Sữa_Tươi 100%" in text_pct
    assert "Hạt Cafe Robusta" not in text_pct


def test_sua_nguyen_lieu_hop_le(admin_client):
    ma_arabica = nl_id("Hạt Cafe Arabica")
    resp = admin_client.post(
        f"/admin/kho/{ma_arabica}/sua",
        data={
            "tenNL": "Hạt Cafe Arabica Cầu Đất",
            "donVi": "Bao 1kg",
            "soLuongTon": "15.25",
            "mucTonToiThieu": "4.5",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    row = sql_one("SELECT tenNL, donVi, soLuongTon, mucTonToiThieu FROM nguyenlieu WHERE maNL = :id", id=ma_arabica)
    assert row["tenNL"] == "Hạt Cafe Arabica Cầu Đất"
    assert row["donVi"] == "Bao 1kg"
    assert Decimal(str(row["soLuongTon"])) == Decimal("15.250")
    assert Decimal(str(row["mucTonToiThieu"])) == Decimal("4.500")


@pytest.mark.parametrize(
    "payload",
    [
        {"tenNL": "   ", "donVi": "kg", "soLuongTon": "10", "mucTonToiThieu": "5"},
        {"tenNL": "Hạt Cafe Arabica", "donVi": "", "soLuongTon": "10", "mucTonToiThieu": "5"},
        {"tenNL": "hạt cafe robusta", "donVi": "kg", "soLuongTon": "10", "mucTonToiThieu": "5"},
        {"tenNL": "Hạt Cafe Arabica", "donVi": "kg", "soLuongTon": "-0.1", "mucTonToiThieu": "5"},
        {"tenNL": "Hạt Cafe Arabica", "donVi": "kg", "soLuongTon": "10", "mucTonToiThieu": "-1"},
        {"tenNL": "Hạt Cafe Arabica", "donVi": "kg", "soLuongTon": "1.2345", "mucTonToiThieu": "5"},
        {"tenNL": "Hạt Cafe Arabica", "donVi": "kg", "soLuongTon": "abc", "mucTonToiThieu": "5"},
    ],
)
def test_sua_nguyen_lieu_khong_hop_le_giu_nguyen_du_lieu(admin_client, payload):
    ma_arabica = nl_id("Hạt Cafe Arabica")
    resp = admin_client.post(f"/admin/kho/{ma_arabica}/sua", data=payload, follow_redirects=True)
    assert resp.status_code == 200
    assert "alert-danger" in resp.data.decode("utf-8")
    row = sql_one("SELECT tenNL, donVi, soLuongTon, mucTonToiThieu FROM nguyenlieu WHERE maNL = :id", id=ma_arabica)
    assert row["tenNL"] == "Hạt Cafe Arabica"
    assert Decimal(str(row["soLuongTon"])) == Decimal("10.000")


def test_xoa_nguyen_lieu_chua_co_phieu_nhap_thanh_cong(admin_client):
    ma_syrup = nl_id("Syrup Đào")
    resp = admin_client.post(f"/admin/kho/{ma_syrup}/xoa", follow_redirects=True)
    assert resp.status_code == 200
    assert sql_scalar("SELECT COUNT(*) FROM nguyenlieu WHERE maNL = :id", id=ma_syrup) == 0


def test_xoa_nguyen_lieu_da_nam_trong_phieu_nhap_bi_chan(admin_client):
    ma_robusta = nl_id("Hạt Cafe Robusta")
    r_create = admin_client.post(
        "/admin/kho/phieu-nhap/tao",
        data={
            "ngayNhap": date.today().isoformat(),
            "lines-0-maNL": str(ma_robusta),
            "lines-0-soLuong": "2",
            "lines-0-donGiaNhap": "120000",
        },
    )
    assert r_create.status_code == 302

    r_del = admin_client.post(f"/admin/kho/{ma_robusta}/xoa", follow_redirects=True)
    assert r_del.status_code == 200
    assert "Nguyên liệu đã có trong phiếu nhập, không thể xóa" in r_del.data.decode("utf-8")
    assert sql_scalar("SELECT COUNT(*) FROM nguyenlieu WHERE maNL = :id", id=ma_robusta) == 1


def test_tao_nhanh_nguyen_lieu_json(admin_client):
    resp = admin_client.post(
        "/admin/kho/nguyen-lieu/tao",
        json={"tenNL": "Bột Matcha Nhật", "donVi": "Gói 500g", "mucTonToiThieu": "3.5"},
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["ok"] is True
    assert body["item"]["tenNL"] == "Bột Matcha Nhật"
    row = sql_one("SELECT soLuongTon, mucTonToiThieu FROM nguyenlieu WHERE maNL = :id", id=body["item"]["maNL"])
    assert Decimal(str(row["soLuongTon"])) == Decimal("0.000")
    assert Decimal(str(row["mucTonToiThieu"])) == Decimal("3.500")

    dup = admin_client.post(
        "/admin/kho/nguyen-lieu/tao",
        json={"tenNL": "Bột Matcha Nhật", "donVi": "kg", "mucTonToiThieu": "5"},
    )
    assert dup.status_code == 400
    assert dup.get_json()["ok"] is False


def test_tao_phieu_nhap_cong_dung_ton_kho_so_le_va_chong_gia_don_vi(admin_client):
    ma_robusta = nl_id("Hạt Cafe Robusta")
    ma_sua = nl_id("Sữa Đặc Ngôi Sao")
    admin_id = user_id("admin")
    khach_id = user_id("khachhang")

    resp = admin_client.post(
        "/admin/kho/phieu-nhap/tao",
        data={
            "ngayNhap": date.today().isoformat(),
            "maNguoiLap": str(khach_id),
            "lines-0-maNL": str(ma_robusta),
            "lines-0-soLuong": "2.5",
            "lines-0-donGiaNhap": "180000",
            "lines-0-donViNhap": "Tấn",
            "lines-1-maNL": str(ma_sua),
            "lines-1-soLuong": "4",
            "lines-1-donGiaNhap": "",
        },
    )
    assert resp.status_code == 302
    assert "/admin/kho/phieu-nhap/" in resp.headers["Location"]

    ton_robusta = sql_scalar("SELECT soLuongTon FROM nguyenlieu WHERE maNL = :id", id=ma_robusta)
    ton_sua = sql_scalar("SELECT soLuongTon FROM nguyenlieu WHERE maNL = :id", id=ma_sua)
    assert Decimal(str(ton_robusta)) == Decimal("29.000")
    assert Decimal(str(ton_sua)) == Decimal("52.000")

    phieu = sql_one("SELECT maPhieu, maNguoiLap FROM phieunhapkho ORDER BY maPhieu DESC LIMIT 1")
    assert phieu["maNguoiLap"] == admin_id

    ct_robusta = sql_one(
        "SELECT soLuong, donGiaNhap, donViNhap FROM chitietphieunhap WHERE maPhieu = :p AND maNL = :n",
        p=phieu["maPhieu"],
        n=ma_robusta,
    )
    assert Decimal(str(ct_robusta["soLuong"])) == Decimal("2.500")
    assert Decimal(str(ct_robusta["donGiaNhap"])) == Decimal("180000.00")
    assert ct_robusta["donViNhap"] == "kg"

    ct_sua = sql_one(
        "SELECT donGiaNhap, donViNhap FROM chitietphieunhap WHERE maPhieu = :p AND maNL = :n",
        p=phieu["maPhieu"],
        n=ma_sua,
    )
    assert Decimal(str(ct_sua["donGiaNhap"])) == Decimal("0.00")
    assert ct_sua["donViNhap"] == "Lon"

    view_resp = admin_client.get(resp.headers["Location"])
    assert view_resp.status_code == 200
    assert f"Phiếu nhập kho #{phieu['maPhieu']}".encode("utf-8") in view_resp.data


@pytest.mark.parametrize(
    "case_name, form_builder",
    [
        ("0_dong", lambda r, a: {"ngayNhap": date.today().isoformat()}),
        (
            "so_luong_0",
            lambda r, a: {
                "ngayNhap": date.today().isoformat(),
                "lines-0-maNL": str(r),
                "lines-0-soLuong": "0",
            },
        ),
        (
            "so_luong_am",
            lambda r, a: {
                "ngayNhap": date.today().isoformat(),
                "lines-0-maNL": str(r),
                "lines-0-soLuong": "-2.5",
            },
        ),
        (
            "don_gia_am",
            lambda r, a: {
                "ngayNhap": date.today().isoformat(),
                "lines-0-maNL": str(r),
                "lines-0-soLuong": "2",
                "lines-0-donGiaNhap": "-1000",
            },
        ),
        (
            "trung_dong",
            lambda r, a: {
                "ngayNhap": date.today().isoformat(),
                "lines-0-maNL": str(r),
                "lines-0-soLuong": "2",
                "lines-1-maNL": str(r),
                "lines-1-soLuong": "3",
            },
        ),
        (
            "nguyen_lieu_khong_ton_tai",
            lambda r, a: {
                "ngayNhap": date.today().isoformat(),
                "lines-0-maNL": str(a),
                "lines-0-soLuong": "5",
                "lines-1-maNL": "999999",
                "lines-1-soLuong": "2",
            },
        ),
        (
            "ngay_qua_tuong_lai",
            lambda r, a: {
                "ngayNhap": (date.today() + timedelta(days=2)).isoformat(),
                "lines-0-maNL": str(r),
                "lines-0-soLuong": "2",
            },
        ),
    ],
)
def test_tao_phieu_nhap_loi_rollback_toan_bo_va_giu_nguyen_ton_kho(admin_client, case_name, form_builder):
    ma_robusta = nl_id("Hạt Cafe Robusta")
    ma_arabica = nl_id("Hạt Cafe Arabica")
    ton_robusta_truoc = sql_scalar("SELECT soLuongTon FROM nguyenlieu WHERE maNL = :id", id=ma_robusta)
    ton_arabica_truoc = sql_scalar("SELECT soLuongTon FROM nguyenlieu WHERE maNL = :id", id=ma_arabica)

    resp = admin_client.post(
        "/admin/kho/phieu-nhap/tao",
        data=form_builder(ma_robusta, ma_arabica),
    )
    assert resp.status_code == 400, f"Case {case_name} phải trả mã lỗi 400"

    assert sql_scalar("SELECT COUNT(*) FROM phieunhapkho") == 0
    assert sql_scalar("SELECT COUNT(*) FROM chitietphieunhap") == 0

    assert sql_scalar("SELECT soLuongTon FROM nguyenlieu WHERE maNL = :id", id=ma_robusta) == ton_robusta_truoc
    assert sql_scalar("SELECT soLuongTon FROM nguyenlieu WHERE maNL = :id", id=ma_arabica) == ton_arabica_truoc
