"""Định nghĩa toàn bộ SQLAlchemy Models cho hệ thống Quản lý quán cafe CAFE ZQ."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from cafeshq import app, csrf, db, login


class VaiTro:
    """Hằng số các vai trò người dùng trong hệ thống."""

    NHAN_VIEN = "NHAN_VIEN"
    THU_NGAN = "THU_NGAN"
    KHACH_HANG = "KHACH_HANG"
    ADMIN = "ADMIN"

    ALL = (NHAN_VIEN, THU_NGAN, KHACH_HANG, ADMIN)


class KenhBan:
    """Hằng số kênh bán hàng trên hóa đơn."""

    TAI_QUAN = "TAI_QUAN"
    ONLINE = "ONLINE"

    ALL = (TAI_QUAN, ONLINE)


class TrangThaiHoaDon:
    """Hằng số trạng thái hóa đơn."""

    NHAP = "NHAP"
    CHO_THANH_TOAN = "CHO_THANH_TOAN"
    DA_THANH_TOAN = "DA_THANH_TOAN"
    HUY = "HUY"

    ALL = (NHAP, CHO_THANH_TOAN, DA_THANH_TOAN, HUY)


class QuyDinh(db.Model):
    """Bảng quy định hệ thống (tỷ lệ % phí phục vụ và số loại món tối đa mỗi đơn)."""

    __tablename__ = "quydinh"

    maQD = db.Column(db.Integer, primary_key=True, autoincrement=True)
    phiPhucVu = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("5.00"))
    soMonToiDa = db.Column(db.Integer, nullable=False, default=10)

    hoa_dons = db.relationship("HoaDon", back_populates="quy_dinh", lazy="select")

    def __repr__(self) -> str:
        return f"<QuyDinh maQD={self.maQD} phi={self.phiPhucVu}% max={self.soMonToiDa}>"


class NguoiDung(db.Model, UserMixin):
    """Lớp cha người dùng sử dụng Single-Table Inheritance trên cột vaiTro."""

    __tablename__ = "nguoidung"

    maND = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tenDangNhap = db.Column(db.String(100), nullable=False, unique=True)
    matKhau = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(150), nullable=True, unique=True)
    vaiTro = db.Column(
        db.Enum(*VaiTro.ALL, name="vaitro_enum"),
        nullable=False,
    )
    soDienThoai = db.Column(db.String(20), nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    __mapper_args__ = {
        "polymorphic_on": vaiTro,
    }

    def get_id(self) -> str:
        """Trả về khóa chính dạng chuỗi cho Flask-Login."""
        return str(self.maND)

    @property
    def is_active(self) -> bool:
        """Tài khoản có active=0 sẽ bị từ chối đăng nhập và vô hiệu phiên."""
        return bool(self.active)

    def set_password(self, raw_password: str) -> None:
        """Băm mật khẩu bằng thuật toán pbkdf2:sha256 của Werkzeug."""
        if not raw_password:
            raise ValueError("Mật khẩu không được để trống.")
        self.matKhau = generate_password_hash(raw_password, method="pbkdf2:sha256")

    def check_password(self, raw_password: str) -> bool:
        """Kiểm tra mật khẩu thô với chuỗi băm trong CSDL."""
        if not self.matKhau or not raw_password:
            return False
        return check_password_hash(self.matKhau, raw_password)

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} maND={self.maND} user={self.tenDangNhap!r} role={self.vaiTro}>"


class NhanVien(NguoiDung):
    """Nhân viên phục vụ / lập đơn tại quán."""

    __mapper_args__ = {
        "polymorphic_identity": VaiTro.NHAN_VIEN,
    }


class ThuNgan(NguoiDung):
    """Nhân viên thu ngân thanh toán tại quán."""

    __mapper_args__ = {
        "polymorphic_identity": VaiTro.THU_NGAN,
    }


class KhachHang(NguoiDung):
    """Khách hàng đặt món trực tuyến."""

    __mapper_args__ = {
        "polymorphic_identity": VaiTro.KHACH_HANG,
    }


class Admin(NguoiDung):
    """Quản trị viên hệ thống & quản lý kho."""

    __mapper_args__ = {
        "polymorphic_identity": VaiTro.ADMIN,
    }


class DanhMuc(db.Model):
    """Danh mục nhóm thực đơn."""

    __tablename__ = "danhmuc"

    maDM = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tenDM = db.Column(db.String(100), nullable=False, unique=True)

    mon_ans = db.relationship("MonAn", back_populates="danh_muc", lazy="select")

    def __repr__(self) -> str:
        return f"<DanhMuc maDM={self.maDM} tenDM={self.tenDM!r}>"


class MonAn(db.Model):
    """Món ăn / thức uống trong thực đơn (hỗ trợ xóa mềm qua cột active)."""

    __tablename__ = "monan"

    maMon = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tenMon = db.Column(db.String(120), nullable=False, unique=True)
    donViTinh = db.Column(db.String(50), nullable=False)
    gia = db.Column(db.Numeric(12, 2), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    maDM = db.Column(
        db.Integer,
        db.ForeignKey("danhmuc.maDM", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False,
    )

    danh_muc = db.relationship("DanhMuc", back_populates="mon_ans")
    chi_tiet_hoa_dons = db.relationship("ChiTietHoaDon", back_populates="mon_an", lazy="select")

    def __repr__(self) -> str:
        return f"<MonAn maMon={self.maMon} tenMon={self.tenMon!r} gia={self.gia}>"


class HoaDon(db.Model):
    """Hóa đơn bán hàng (tại quán hoặc online)."""

    __tablename__ = "hoadon"

    maHD = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ngayLap = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    kenhBan = db.Column(
        db.Enum(*KenhBan.ALL, name="kenhban_enum"),
        nullable=False,
        default=KenhBan.TAI_QUAN,
    )
    trangThai = db.Column(
        db.Enum(*TrangThaiHoaDon.ALL, name="trangthai_enum"),
        nullable=False,
        default=TrangThaiHoaDon.NHAP,
        index=True,
    )
    phiPhucVu = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    maQD = db.Column(
        db.Integer,
        db.ForeignKey("quydinh.maQD", onupdate="CASCADE", ondelete="SET NULL"),
        nullable=True,
    )
    maNV = db.Column(
        db.Integer,
        db.ForeignKey("nguoidung.maND", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=True,
    )
    maThuNgan = db.Column(
        db.Integer,
        db.ForeignKey("nguoidung.maND", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=True,
    )
    maKH = db.Column(
        db.Integer,
        db.ForeignKey("nguoidung.maND", onupdate="CASCADE", ondelete="SET NULL"),
        nullable=True,
    )

    quy_dinh = db.relationship("QuyDinh", back_populates="hoa_dons")
    nhan_vien = db.relationship("NguoiDung", foreign_keys=[maNV])
    thu_ngan = db.relationship("NguoiDung", foreign_keys=[maThuNgan])
    khach_hang = db.relationship("NguoiDung", foreign_keys=[maKH])
    chi_tiets = db.relationship(
        "ChiTietHoaDon",
        back_populates="hoa_don",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def tinh_tong_tien_truoc_phi(self) -> Decimal:
        """Tính tổng tiền hàng trước phí phục vụ từ các dòng chi tiết hóa đơn."""
        from cafeshq import dao

        return dao.tinh_tong_tien_truoc_phi(self.chi_tiets)

    def tinh_phi_phuc_vu(self) -> Decimal:
        """Tính tiền phí phục vụ (làm tròn 1 VNĐ ROUND_HALF_UP)."""
        from cafeshq import dao

        tong_truoc_phi = self.tinh_tong_tien_truoc_phi()
        return dao.tinh_phi_phuc_vu(tong_truoc_phi, self.phiPhucVu)

    def tinh_tong_thanh_toan(self) -> Decimal:
        """Tính tổng số tiền khách phải thanh toán (tạm tính + phí phục vụ)."""
        from cafeshq import dao

        return dao.tinh_tong_thanh_toan(self.chi_tiets, self.phiPhucVu)

    def __repr__(self) -> str:
        return f"<HoaDon maHD={self.maHD} kenh={self.kenhBan} status={self.trangThai}>"


class ChiTietHoaDon(db.Model):
    """Chi tiết từng món trong hóa đơn, chốt donGia tại thời điểm bán."""

    __tablename__ = "chitiethoadon"

    maHD = db.Column(
        db.Integer,
        db.ForeignKey("hoadon.maHD", onupdate="CASCADE", ondelete="CASCADE"),
        primary_key=True,
    )
    maMon = db.Column(
        db.Integer,
        db.ForeignKey("monan.maMon", onupdate="CASCADE", ondelete="RESTRICT"),
        primary_key=True,
    )
    soLuong = db.Column(db.Integer, nullable=False)
    donGia = db.Column(db.Numeric(12, 2), nullable=False)

    hoa_don = db.relationship("HoaDon", back_populates="chi_tiets")
    mon_an = db.relationship("MonAn", back_populates="chi_tiet_hoa_dons")

    @property
    def thanh_tien(self) -> Decimal:
        """Thành tiền của dòng chi tiết."""
        from cafeshq import dao

        return dao.tinh_thanh_tien_dong(self.donGia, self.soLuong)

    def __repr__(self) -> str:
        return f"<ChiTietHoaDon maHD={self.maHD} maMon={self.maMon} sl={self.soLuong} gia={self.donGia}>"


class NguyenLieu(db.Model):
    """Nguyên liệu tồn kho."""

    __tablename__ = "nguyenlieu"

    maNL = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tenNL = db.Column(db.String(120), nullable=False, unique=True)
    donVi = db.Column(db.String(50), nullable=False)
    soLuongTon = db.Column(db.Numeric(12, 3), nullable=False, default=Decimal("0.000"))
    mucTonToiThieu = db.Column(db.Numeric(12, 3), nullable=False, default=Decimal("5.000"))

    chi_tiet_phieu_nhaps = db.relationship(
        "ChiTietPhieuNhap",
        back_populates="nguyen_lieu",
        lazy="select",
    )

    @property
    def sap_het_hang(self) -> bool:
        """Chỉ cảnh báo khi tồn kho nhỏ hơn hẳn (<) mức tồn tối thiểu."""
        return Decimal(str(self.soLuongTon)) < Decimal(str(self.mucTonToiThieu))

    def __repr__(self) -> str:
        return f"<NguyenLieu maNL={self.maNL} tenNL={self.tenNL!r} ton={self.soLuongTon}>"


class PhieuNhapKho(db.Model):
    """Phiếu nhập kho nguyên liệu (do ADMIN lập)."""

    __tablename__ = "phieunhapkho"

    maPhieu = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ngayNhap = db.Column(db.DateTime, nullable=False, default=datetime.now)
    maNguoiLap = db.Column(
        db.Integer,
        db.ForeignKey("nguoidung.maND", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False,
    )

    nguoi_lap = db.relationship("NguoiDung", foreign_keys=[maNguoiLap])
    chi_tiets = db.relationship(
        "ChiTietPhieuNhap",
        back_populates="phieu_nhap",
        cascade="all, delete-orphan",
        lazy="select",
    )

    @property
    def tong_tien_nhap(self) -> Decimal:
        """Tổng giá trị tiền nhập của phiếu."""
        total = Decimal("0")
        for ct in self.chi_tiets:
            total += Decimal(str(ct.soLuong)) * Decimal(str(ct.donGiaNhap))
        return total.quantize(Decimal("1"), rounding="ROUND_HALF_UP")

    def __repr__(self) -> str:
        return f"<PhieuNhapKho maPhieu={self.maPhieu} maNguoiLap={self.maNguoiLap}>"


class ChiTietPhieuNhap(db.Model):
    """Chi tiết nguyên liệu trong phiếu nhập kho."""

    __tablename__ = "chitietphieunhap"

    maPhieu = db.Column(
        db.Integer,
        db.ForeignKey("phieunhapkho.maPhieu", onupdate="CASCADE", ondelete="CASCADE"),
        primary_key=True,
    )
    maNL = db.Column(
        db.Integer,
        db.ForeignKey("nguyenlieu.maNL", onupdate="CASCADE", ondelete="RESTRICT"),
        primary_key=True,
    )
    soLuong = db.Column(db.Numeric(12, 3), nullable=False)
    donGiaNhap = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    donViNhap = db.Column(db.String(50), nullable=False)

    phieu_nhap = db.relationship("PhieuNhapKho", back_populates="chi_tiets")
    nguyen_lieu = db.relationship("NguyenLieu", back_populates="chi_tiet_phieu_nhaps")

    @property
    def thanh_tien(self) -> Decimal:
        """Thành tiền dòng nhập kho."""
        return (Decimal(str(self.soLuong)) * Decimal(str(self.donGiaNhap))).quantize(
            Decimal("1"), rounding="ROUND_HALF_UP"
        )

    def __repr__(self) -> str:
        return f"<ChiTietPhieuNhap maPhieu={self.maPhieu} maNL={self.maNL} sl={self.soLuong}>"
