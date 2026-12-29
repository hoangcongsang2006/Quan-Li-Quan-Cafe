"""Script nạp dữ liệu mẫu kèm link ảnh sản phẩm chuẩn cho quán Cafe (giống ccapp/seed.py)."""

import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from sqlalchemy import func, select, text

from cafeapp import app, build_mysql_uri, dao, db, get_configured_db_name
from cafeapp.models import (
    ChiTietHoaDon,
    HoaDon,
    KenhBan,
    MonAn,
    NguoiDung,
    QuyDinh,
    TrangThaiHoaDon,
)


def seed_demo_orders() -> int:
    """Tạo thêm một vài hóa đơn mẫu để màn hình Thống kê, Thu ngân và Đơn hàng có sẵn dữ liệu trực quan."""
    if (db.session.scalar(select(func.count(HoaDon.maHD))) or 0) > 0:
        return 0

    nv = db.session.scalar(select(NguoiDung).where(NguoiDung.tenDangNhap == "nhanvien"))
    tn = db.session.scalar(select(NguoiDung).where(NguoiDung.tenDangNhap == "thungan"))
    kh = db.session.scalar(select(NguoiDung).where(NguoiDung.tenDangNhap == "khachhang"))
    qd = db.session.scalar(select(QuyDinh).order_by(QuyDinh.maQD.desc()))
    mon_map = {m.tenMon: m for m in db.session.scalars(select(MonAn)).all()}

    if not (nv and tn and kh and mon_map):
        return 0

    phi = Decimal(str(qd.phiPhucVu)) if qd else Decimal("5.00")
    ma_qd = qd.maQD if qd else None
    now = datetime.now()

    sample_Specs = [
        # (ngayLap, kenh, trangThai, maNV, maTN, maKH, [(tenMon, sl), ...])
        (
            now - timedelta(days=2, hours=3),
            KenhBan.TAI_QUAN,
            TrangThaiHoaDon.DA_THANH_TOAN,
            nv.maND,
            tn.maND,
            None,
            [("Cà phê sữa", 2), ("Bánh Croissant Bơ", 2), ("Trà đào cam sả", 1)],
        ),
        (
            now - timedelta(days=1, hours=2),
            KenhBan.ONLINE,
            TrangThaiHoaDon.DA_THANH_TOAN,
            None,
            None,
            kh.maND,
            [("Matcha đá xay", 2), ("Bánh Tiramisu", 1)],
        ),
        (
            now - timedelta(hours=4),
            KenhBan.TAI_QUAN,
            TrangThaiHoaDon.DA_THANH_TOAN,
            nv.maND,
            tn.maND,
            None,
            [("Bạc xỉu", 3), ("Cold Brew Cam Sả", 1), ("Cacao sữa nóng", 1)],
        ),
        (
            now - timedelta(minutes=25),
            KenhBan.TAI_QUAN,
            TrangThaiHoaDon.CHO_THANH_TOAN,
            nv.maND,
            None,
            None,
            [("Cà phê đen đá", 2), ("Bánh Tiramisu", 1)],
        ),
    ]

    created = 0
    for dt, kenh, status, ma_nv, ma_tn, ma_kh, lines in sample_Specs:
        hd = HoaDon(
            ngayLap=dt,
            kenhBan=kenh,
            trangThai=status,
            phiPhucVu=phi,
            maQD=ma_qd,
            maNV=ma_nv,
            maThuNgan=ma_tn,
            maKH=ma_kh,
        )
        db.session.add(hd)
        db.session.flush()
        for ten_mon, sl in lines:
            mon = mon_map.get(ten_mon)
            if mon:
                db.session.add(
                    ChiTietHoaDon(
                        maHD=hd.maHD,
                        maMon=mon.maMon,
                        soLuong=sl,
                        donGia=Decimal(str(mon.gia)),
                    )
                )
        created += 1

    db.session.commit()
    return created


if __name__ == "__main__":
    from sqlalchemy import create_engine

    with app.app_context():
        db_name = get_configured_db_name()
        server_engine = create_engine(build_mysql_uri(include_db=False))
        try:
            with server_engine.connect() as conn:
                existing_tables = conn.execute(
                    text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = :s"),
                    {"s": db_name},
                ).scalar_one()
        finally:
            server_engine.dispose()

        if existing_tables == 0:
            dao.init_database(db_name=db_name, drop=False)
            print(f"Đã tự động khởi tạo cấu trúc bảng cho CSDL '{db_name}'.")

        summary = dao.seed_database()
        demo_hd = seed_demo_orders()
        print(
            f"Đã nạp dữ liệu mẫu thành công cho '{db_name}': "
            + ", ".join(f"{k}: +{v}" for k, v in summary.items())
            + f", hoadon_mau: +{demo_hd}"
        )
