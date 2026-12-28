"""Kiểm thử hàm tính tiền (không cần MySQL)."""

from decimal import Decimal

import pytest

from cafeshq import dao
from cafeshq.models import ChiTietHoaDon, HoaDon


def test_vi_du_figma_168000():
    items = [(Decimal("45000"), 3), (Decimal("25000"), 1)]
    tam_tinh = dao.tinh_tong_tien_truoc_phi(items)
    assert tam_tinh == Decimal("160000")
    assert dao.tinh_phi_phuc_vu(tam_tinh, Decimal("5")) == Decimal("8000")
    assert dao.tinh_tong_thanh_toan(items, Decimal("5")) == Decimal("168000")


def test_hoadon_methods():
    hd = HoaDon(phiPhucVu=Decimal("5.00"))
    hd.chi_tiets = [
        ChiTietHoaDon(maMon=1, soLuong=3, donGia=Decimal("45000.00")),
        ChiTietHoaDon(maMon=2, soLuong=1, donGia=Decimal("25000.00")),
    ]
    assert hd.tinh_tong_tien_truoc_phi() == Decimal("160000")
    assert hd.tinh_phi_phuc_vu() == Decimal("8000")
    assert hd.tinh_tong_thanh_toan() == Decimal("168000")


@pytest.mark.parametrize(
    "tong, ty_le, expected",
    [
        ("10010", "5", "501"),
        ("10030", "5", "502"),
        ("10", "5", "1"),
        ("9", "5", "0"),
        ("33333", "7.5", "2500"),
        ("160000", "0", "0"),
        ("160000", "100", "160000"),
    ],
)
def test_lam_tron_phi_phuc_vu(tong, ty_le, expected):
    assert dao.tinh_phi_phuc_vu(Decimal(tong), Decimal(ty_le)) == Decimal(expected)


def test_ket_qua_la_decimal():
    assert isinstance(dao.tinh_tong_thanh_toan([(25000, 1)], 5), Decimal)


@pytest.mark.parametrize("sl", [0, -1, "0", "-2.5"])
def test_so_luong_khong_duong_bi_tu_choi(sl):
    with pytest.raises(ValueError):
        dao.tinh_thanh_tien_dong(Decimal("25000"), sl)
    with pytest.raises(ValueError):
        dao.tinh_tong_tien_truoc_phi([(Decimal("25000"), sl)])


@pytest.mark.parametrize("ty_le", ["-0.01", "-5", "100.01", "150"])
def test_ty_le_ngoai_0_100_bi_tu_choi(ty_le):
    with pytest.raises(ValueError):
        dao.tinh_phi_phuc_vu(Decimal("160000"), Decimal(ty_le))
    with pytest.raises(ValueError):
        dao.tinh_tong_thanh_toan([(45000, 1)], Decimal(ty_le))


def test_don_gia_am_bi_tu_choi():
    with pytest.raises(ValueError):
        dao.tinh_thanh_tien_dong(Decimal("-1"), 1)


def test_gia_tri_khong_phai_so_bi_tu_choi():
    with pytest.raises(ValueError):
        dao.tinh_thanh_tien_dong("abc", 1)
    with pytest.raises(ValueError):
        dao.tinh_phi_phuc_vu(Decimal("100"), "NaN")
