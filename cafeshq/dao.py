"""Tầng truy xuất dữ liệu (DAO), xử lý nghiệp vụ, tính tiền và thực thi SQL cho CAFE ZQ."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from cafeshq import BASE_DIR, app, build_mysql_uri, csrf, db, get_configured_db_name, login
from cafeshq.models import (
    Admin,
    ChiTietHoaDon,
    ChiTietPhieuNhap,
    DanhMuc,
    HoaDon,
    KenhBan,
    KhachHang,
    MonAn,
    NguoiDung,
    NguyenLieu,
    NhanVien,
    PhieuNhapKho,
    QuyDinh,
    ThuNgan,
    TrangThaiHoaDon,
    VaiTro,
)

DB_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_DUMMY_PASSWORD_HASH = generate_password_hash(
    "cafezq-dummy-constant-time-password-2026",
    method="pbkdf2:sha256",
)

ROLE_CLASS_MAP: dict[str, type[NguoiDung]] = {
    VaiTro.ADMIN: Admin,
    VaiTro.NHAN_VIEN: NhanVien,
    VaiTro.THU_NGAN: ThuNgan,
    VaiTro.KHACH_HANG: KhachHang,
}


def _to_decimal(value: Any, label: str = "Giá trị") -> Decimal:
    """Chuyển đổi an toàn sang Decimal, từ chối float NaN/Inf hoặc kiểu không hợp lệ."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} không hợp lệ.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{label} phải là số hợp lệ.") from exc
    if not dec.is_finite():
        raise ValueError(f"{label} phải là số hữu hạn.")
    return dec


def tinh_thanh_tien_dong(don_gia: Any, so_luong: Any) -> Decimal:
    """Tính thành tiền của 1 dòng hàng hóa (đơn giá >= 0, số lượng > 0)."""
    gia = _to_decimal(don_gia, "Đơn giá")
    sl = _to_decimal(so_luong, "Số lượng")

    if sl <= Decimal("0"):
        raise ValueError("Số lượng phải lớn hơn 0.")
    if gia < Decimal("0"):
        raise ValueError("Đơn giá không được âm.")

    return (gia * sl).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _extract_gia_va_so_luong(item: Any) -> tuple[Any, Any]:
    """Trích xuất (don_gia, so_luong) từ object model, dict hoặc tuple."""
    if hasattr(item, "donGia") and hasattr(item, "soLuong"):
        return item.donGia, item.soLuong
    if isinstance(item, dict):
        if "donGia" in item and "soLuong" in item:
            return item["donGia"], item["soLuong"]
        if "gia" in item and "so_luong" in item:
            return item["gia"], item["so_luong"]
        if "don_gia" in item and "so_luong" in item:
            return item["don_gia"], item["so_luong"]
    if isinstance(item, (tuple, list)) and len(item) == 2:
        return item[0], item[1]
    raise ValueError("Dòng chi tiết tính tiền không đúng định dạng.")


def tinh_tong_tien_truoc_phi(items: Iterable[Any]) -> Decimal:
    """Tính tổng tiền hàng trước phí phục vụ."""
    tong = Decimal("0")
    for item in items:
        don_gia, so_luong = _extract_gia_va_so_luong(item)
        tong += tinh_thanh_tien_dong(don_gia, so_luong)
    return tong.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def tinh_phi_phuc_vu(tong_truoc_phi: Any, ty_le_phan_tram: Any) -> Decimal:
    """Tính tiền phí phục vụ từ tổng trước phí và tỷ lệ % trong [0, 100].

    Làm tròn đến 1 VNĐ theo quy tắc ROUND_HALF_UP.
    """
    tong = _to_decimal(tong_truoc_phi, "Tổng tiền trước phí")
    ty_le = _to_decimal(ty_le_phan_tram, "Tỷ lệ phí phục vụ")

    if tong < Decimal("0"):
        raise ValueError("Tổng tiền trước phí không được âm.")
    if ty_le < Decimal("0") or ty_le > Decimal("100"):
        raise ValueError("Tỷ lệ phí phục vụ phải nằm trong khoảng từ 0 đến 100.")

    phi = (tong * ty_le) / Decimal("100")
    return phi.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def tinh_tong_thanh_toan(items: Iterable[Any], ty_le_phan_tram: Any = Decimal("0")) -> Decimal:
    """Tính tổng tiền khách phải thanh toán (tổng trước phí + phí phục vụ)."""
    truoc_phi = tinh_tong_tien_truoc_phi(items)
    phi = tinh_phi_phuc_vu(truoc_phi, ty_le_phan_tram)
    return truoc_phi + phi


def split_sql_script(sql_text: str) -> list[str]:
    """Tách kịch bản SQL có sử dụng chỉ thị `DELIMITER` thành danh sách các câu lệnh.

    Xử lý chính xác:
    - Chỉ thị `DELIMITER <ký_hiệu>` đổi dấu kết thúc lệnh (không đẩy chỉ thị này lên MySQL server).
    - Dấu phân cách nằm bên trong chuỗi `'...'`, `"..."`, định danh `` `...` ``.
    - Chú thích dòng (`-- ...`, `#...`) và chú thích khối (`/* ... */`).
    """
    if not sql_text:
        return []

    normalized = sql_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    statements: list[str] = []
    buffer: list[str] = []
    delimiter = ";"

    in_quote: str | None = None
    in_block_comment = False

    for line in lines:
        if in_quote is None and not in_block_comment:
            stripped_line = line.strip()
            delim_match = re.match(r"^DELIMITER\s+(\S+)\s*$", stripped_line, flags=re.IGNORECASE)
            if delim_match:
                pending = "".join(buffer).strip()
                if pending:
                    statements.append(pending)
                buffer.clear()
                delimiter = delim_match.group(1)
                continue

        i = 0
        line_with_nl = line + "\n"
        n = len(line_with_nl)
        delim_len = len(delimiter)

        while i < n:
            ch = line_with_nl[i]

            if in_block_comment:
                if line_with_nl[i : i + 2] == "*/":
                    buffer.append("*/")
                    in_block_comment = False
                    i += 2
                else:
                    buffer.append(ch)
                    i += 1
                continue

            if in_quote is not None:
                if ch == "\\" and in_quote in ("'", '"') and i + 1 < n:
                    buffer.append(line_with_nl[i : i + 2])
                    i += 2
                    continue
                if ch == in_quote:
                    if i + 1 < n and line_with_nl[i + 1] == in_quote:
                        buffer.append(line_with_nl[i : i + 2])
                        i += 2
                        continue
                    buffer.append(ch)
                    in_quote = None
                    i += 1
                    continue
                buffer.append(ch)
                i += 1
                continue

            if line_with_nl[i : i + 2] == "/*":
                in_block_comment = True
                buffer.append("/*")
                i += 2
                continue

            if line_with_nl[i : i + 2] == "--" and (
                i + 2 >= n or line_with_nl[i + 2].isspace()
            ):
                buffer.append("\n")
                break

            if ch == "#" and not delimiter.startswith("#"):
                buffer.append("\n")
                break

            if ch in ("'", '"', "`"):
                in_quote = ch
                buffer.append(ch)
                i += 1
                continue

            if delim_len > 0 and line_with_nl[i : i + delim_len] == delimiter:
                stmt = "".join(buffer).strip()
                if stmt:
                    statements.append(stmt)
                buffer.clear()
                i += delim_len
                continue

            buffer.append(ch)
            i += 1

    trailing = "".join(buffer).strip()
    if trailing:
        statements.append(trailing)

    return statements


def validate_db_name(db_name: str) -> str:
    """Kiểm tra tên database chỉ gồm chữ cái, chữ số và gạch dưới để chống SQL Injection."""
    cleaned = (db_name or "").strip()
    if not cleaned or not DB_NAME_PATTERN.fullmatch(cleaned):
        raise ValueError(
            f"Tên cơ sở dữ liệu không hợp lệ: {db_name!r}. "
            "Chỉ cho phép chữ cái (A-Z, a-z), chữ số (0-9) và dấu gạch dưới (_)."
        )
    return cleaned


def run_sql_file(sql_path: str | Path, connection) -> int:
    """Đọc file SQL, tách lệnh theo DELIMITER và thực thi tuần tự trên connection."""
    path = Path(sql_path)
    sql_content = path.read_text(encoding="utf-8")
    statements = split_sql_script(sql_content)
    for stmt in statements:
        connection.exec_driver_sql(stmt)
    return len(statements)


def init_database(
    db_name: str | None = None,
    drop: bool = False,
    schema_path: str | Path | None = None,
) -> int:
    """Khởi tạo database utf8mb4_unicode_ci và chạy schema.sql.

    Nếu database đã có bảng mà `drop=False` thì báo lỗi RuntimeError, tuyệt đối không ghi đè.
    """
    target_db = validate_db_name(db_name if db_name is not None else get_configured_db_name())
    resolved_schema = Path(schema_path) if schema_path else (BASE_DIR / "data" / "schema.sql")

    if not resolved_schema.is_file():
        raise FileNotFoundError(f"Không tìm thấy file schema tại: {resolved_schema}")

    db.session.remove()
    db.engine.dispose()

    server_engine = create_engine(build_mysql_uri(include_db=False))
    try:
        with server_engine.begin() as conn:
            existing_tables = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = :schema_name"
                ),
                {"schema_name": target_db},
            ).scalar_one()

            if existing_tables > 0 and not drop:
                raise RuntimeError(
                    f"Cơ sở dữ liệu '{target_db}' đã tồn tại {existing_tables} bảng. "
                    "Để xóa và khởi tạo lại, hãy dùng tùy chọn --drop."
                )

            if drop:
                conn.exec_driver_sql(f"DROP DATABASE IF EXISTS `{target_db}`")

            conn.exec_driver_sql(
                f"CREATE DATABASE IF NOT EXISTS `{target_db}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        server_engine.dispose()

    db_engine = create_engine(build_mysql_uri(include_db=True, db_name_override=target_db))
    try:
        with db_engine.begin() as conn:
            executed_count = run_sql_file(resolved_schema, conn)
    finally:
        db_engine.dispose()

    db.engine.dispose()
    return executed_count


def seed_database(seed_path: str | Path | None = None) -> dict[str, int]:
    """Nạp dữ liệu mẫu từ seed.json một cách idempotent (chạy lại nhiều lần vẫn an toàn)."""
    resolved_seed = Path(seed_path) if seed_path else (BASE_DIR / "data" / "seed.json")
    data = json.loads(resolved_seed.read_text(encoding="utf-8"))

    summary = {
        "quydinh": 0,
        "nguoidung": 0,
        "danhmuc": 0,
        "monan": 0,
        "nguyenlieu": 0,
    }

    try:
        qd_data = data.get("quydinh")
        if qd_data and db.session.scalar(select(func.count(QuyDinh.maQD))) == 0:
            qd = QuyDinh(
                phiPhucVu=Decimal(str(qd_data.get("phiPhucVu", "5.00"))),
                soMonToiDa=int(qd_data.get("soMonToiDa", 10)),
            )
            db.session.add(qd)
            summary["quydinh"] += 1

        for u_item in data.get("nguoidung", []):
            username = u_item["tenDangNhap"].strip()
            existing_user = db.session.scalar(
                select(NguoiDung).where(NguoiDung.tenDangNhap == username)
            )
            if existing_user is None:
                role = u_item["vaiTro"]
                cls = ROLE_CLASS_MAP.get(role)
                if cls is None:
                    raise ValueError(f"Vai trò không hợp lệ trong seed.json: {role!r}")
                user = cls(
                    tenDangNhap=username,
                    email=(u_item.get("email") or "").strip() or None,
                    soDienThoai=(u_item.get("soDienThoai") or "").strip() or None,
                    active=bool(u_item.get("active", 1)),
                )
                user.set_password(u_item["matKhau"])
                db.session.add(user)
                summary["nguoidung"] += 1

        db.session.flush()

        dm_map: dict[str, DanhMuc] = {
            dm.tenDM: dm for dm in db.session.scalars(select(DanhMuc)).all()
        }
        for dm_item in data.get("danhmuc", []):
            ten_dm = dm_item["tenDM"].strip()
            if ten_dm not in dm_map:
                dm = DanhMuc(tenDM=ten_dm)
                db.session.add(dm)
                db.session.flush()
                dm_map[ten_dm] = dm
                summary["danhmuc"] += 1

        for m_item in data.get("monan", []):
            ten_mon = m_item["tenMon"].strip()
            existing_mon = db.session.scalar(select(MonAn).where(MonAn.tenMon == ten_mon))
            if existing_mon is None:
                dm_obj = dm_map.get(m_item["danhMuc"].strip())
                if dm_obj is None:
                    raise ValueError(f"Danh mục {m_item['danhMuc']!r} chưa tồn tại khi seed món.")
                mon = MonAn(
                    tenMon=ten_mon,
                    donViTinh=m_item["donViTinh"].strip(),
                    gia=Decimal(str(m_item["gia"])),
                    active=bool(m_item.get("active", 1)),
                    maDM=dm_obj.maDM,
                )
                db.session.add(mon)
                summary["monan"] += 1

        for nl_item in data.get("nguyenlieu", []):
            ten_nl = nl_item["tenNL"].strip()
            existing_nl = db.session.scalar(
                select(NguyenLieu).where(NguyenLieu.tenNL == ten_nl)
            )
            if existing_nl is None:
                nl = NguyenLieu(
                    tenNL=ten_nl,
                    donVi=nl_item["donVi"].strip(),
                    soLuongTon=Decimal(str(nl_item["soLuongTon"])),
                    mucTonToiThieu=Decimal(str(nl_item.get("mucTonToiThieu", "5.000"))),
                )
                db.session.add(nl)
                summary["nguyenlieu"] += 1

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return summary


def get_active_user_by_id(user_id: int | str) -> NguoiDung | None:
    """Nạp người dùng cho user_loader; trả về None nếu không tồn tại hoặc đã bị khóa (active=0)."""
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    user = db.session.get(NguoiDung, uid)
    if user is None or not user.is_active:
        return None
    return user


def authenticate_user(ten_dang_nhap: str, mat_khau: str) -> NguoiDung | None:
    """Xác thực đăng nhập với thời gian phản hồi đồng nhất (chống dò tên tài khoản)."""
    username = (ten_dang_nhap or "").strip()
    raw_pw = mat_khau or ""

    user = None
    if username:
        user = db.session.scalar(
            select(NguoiDung).where(NguoiDung.tenDangNhap == username)
        )

    if user is None:
        check_password_hash(_DUMMY_PASSWORD_HASH, raw_pw or "invalid")
        return None

    password_ok = user.check_password(raw_pw)
    if not password_ok or not user.is_active:
        return None

    return user


def register_customer(
    ten_dang_nhap: str,
    mat_khau: str,
    xac_nhan_mat_khau: str,
    email: str | None = None,
    so_dien_thoai: str | None = None,
) -> KhachHang:
    """Đăng ký tài khoản mới - LUÔN LUÔN tạo vai trò KHACH_HANG."""
    username = (ten_dang_nhap or "").strip()
    cleaned_email = (email or "").strip() or None
    cleaned_phone = (so_dien_thoai or "").strip() or None
    raw_pw = mat_khau or ""
    confirm_pw = xac_nhan_mat_khau or ""

    if not username:
        raise ValueError("Tên đăng nhập không được để trống.")
    if len(username) < 3 or len(username) > 100:
        raise ValueError("Tên đăng nhập phải từ 3 đến 100 ký tự.")
    if " " in username:
        raise ValueError("Tên đăng nhập không được chứa khoảng trắng.")

    if cleaned_email is not None:
        if len(cleaned_email) > 150 or not EMAIL_PATTERN.fullmatch(cleaned_email):
            raise ValueError("Địa chỉ email không hợp lệ.")

    if len(raw_pw) < 8:
        raise ValueError("Mật khẩu phải có ít nhất 8 ký tự.")
    if raw_pw != confirm_pw:
        raise ValueError("Mật khẩu nhập lại không khớp.")

    dup_user = db.session.scalar(
        select(NguoiDung).where(func.lower(NguoiDung.tenDangNhap) == username.lower())
    )
    if dup_user is not None:
        raise ValueError("Tên đăng nhập này đã được sử dụng.")

    if cleaned_email is not None:
        dup_email = db.session.scalar(
            select(NguoiDung).where(func.lower(NguoiDung.email) == cleaned_email.lower())
        )
        if dup_email is not None:
            raise ValueError("Email này đã được đăng ký cho một tài khoản khác.")

    khach = KhachHang(
        tenDangNhap=username,
        email=cleaned_email,
        soDienThoai=cleaned_phone,
        active=True,
    )
    khach.set_password(raw_pw)

    try:
        db.session.add(khach)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Tên đăng nhập hoặc email đã tồn tại trong hệ thống.") from exc

    return khach


def escape_like(keyword: str) -> str:
    """Escape các ký tự đại diện `%`, `_` và `\\` trước khi đưa vào mệnh đề LIKE."""
    return (
        keyword.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def parse_decimal_value(
    raw_value: Any,
    label: str,
    *,
    max_decimals: int = 3,
    allow_zero: bool = True,
) -> Decimal:
    """Kiểm tra và chuyển chuỗi nhập liệu thành số Decimal không âm với giới hạn chữ số thập phân."""
    text_val = "" if raw_value is None else str(raw_value).strip()
    if text_val == "":
        raise ValueError(f"{label} không được để trống.")

    dec = _to_decimal(text_val, label)

    if allow_zero and dec < Decimal("0"):
        raise ValueError(f"{label} phải lớn hơn hoặc bằng 0.")
    if not allow_zero and dec <= Decimal("0"):
        raise ValueError(f"{label} phải lớn hơn 0.")

    normalized = dec.normalize()
    exponent = normalized.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -max_decimals:
        raise ValueError(f"{label} chỉ được phép tối đa {max_decimals} chữ số thập phân.")

    quant = Decimal("1") if max_decimals == 0 else Decimal("0." + "0" * (max_decimals - 1) + "1")
    return dec.quantize(quant)


def list_nguyen_lieu(q: str | None = None) -> list[NguyenLieu]:
    """Lấy danh sách nguyên liệu, hỗ trợ tìm kiếm không phân biệt hoa thường và escape LIKE."""
    stmt = select(NguyenLieu)
    keyword = (q or "").strip()
    if keyword:
        escaped = escape_like(keyword)
        stmt = stmt.where(
            func.lower(NguyenLieu.tenNL).like(f"%{escaped.lower()}%", escape="\\")
        )
    stmt = stmt.order_by(NguyenLieu.maNL.asc())
    return list(db.session.scalars(stmt).all())


def count_nguyen_lieu_sap_het() -> int:
    """Đếm tổng số nguyên liệu trong kho đang ở dưới mức tồn tối thiểu (<)."""
    stmt = (
        select(func.count(NguyenLieu.maNL))
        .where(NguyenLieu.soLuongTon < NguyenLieu.mucTonToiThieu)
    )
    return int(db.session.scalar(stmt) or 0)


def create_nguyen_lieu(
    ten_nl: str,
    don_vi: str,
    muc_ton_toi_thieu_raw: Any = "5",
    so_luong_ton_raw: Any = "0",
) -> NguyenLieu:
    """Tạo mới một mặt hàng nguyên liệu (tồn ban đầu mặc định 0)."""
    cleaned_ten = (ten_nl or "").strip()
    cleaned_don_vi = (don_vi or "").strip()

    if not cleaned_ten:
        raise ValueError("Tên nguyên liệu không được để trống.")
    if len(cleaned_ten) > 120:
        raise ValueError("Tên nguyên liệu tối đa 120 ký tự.")
    if not cleaned_don_vi:
        raise ValueError("Đơn vị tính không được để trống.")
    if len(cleaned_don_vi) > 50:
        raise ValueError("Đơn vị tính tối đa 50 ký tự.")

    so_luong_ton = parse_decimal_value(
        so_luong_ton_raw,
        "Số lượng tồn",
        max_decimals=3,
        allow_zero=True,
    )
    muc_toi_thieu = parse_decimal_value(
        muc_ton_toi_thieu_raw if str(muc_ton_toi_thieu_raw).strip() != "" else "0",
        "Mức tồn tối thiểu",
        max_decimals=3,
        allow_zero=True,
    )

    dup = db.session.scalar(
        select(NguyenLieu).where(func.lower(NguyenLieu.tenNL) == cleaned_ten.lower())
    )
    if dup is not None:
        raise ValueError(f"Nguyên liệu '{cleaned_ten}' đã tồn tại.")

    nl = NguyenLieu(
        tenNL=cleaned_ten,
        donVi=cleaned_don_vi,
        soLuongTon=so_luong_ton,
        mucTonToiThieu=muc_toi_thieu,
    )
    try:
        db.session.add(nl)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError(f"Nguyên liệu '{cleaned_ten}' đã tồn tại.") from exc

    return nl


def update_nguyen_lieu(
    ma_nl: int,
    ten_nl: str,
    don_vi: str,
    so_luong_ton_raw: Any,
    muc_ton_toi_thieu_raw: Any,
) -> NguyenLieu:
    """Cập nhật thông tin & kiểm kê tồn kho nguyên liệu."""
    nl = db.session.get(NguyenLieu, ma_nl)
    if nl is None:
        raise LookupError("Không tìm thấy nguyên liệu cần sửa.")

    cleaned_ten = (ten_nl or "").strip()
    cleaned_don_vi = (don_vi or "").strip()

    if not cleaned_ten:
        raise ValueError("Tên nguyên liệu không được để trống.")
    if len(cleaned_ten) > 120:
        raise ValueError("Tên nguyên liệu tối đa 120 ký tự.")
    if not cleaned_don_vi:
        raise ValueError("Đơn vị tính không được để trống.")
    if len(cleaned_don_vi) > 50:
        raise ValueError("Đơn vị tính tối đa 50 ký tự.")

    so_luong_ton = parse_decimal_value(
        so_luong_ton_raw,
        "Số lượng tồn",
        max_decimals=3,
        allow_zero=True,
    )
    muc_toi_thieu = parse_decimal_value(
        muc_ton_toi_thieu_raw,
        "Mức tồn tối thiểu",
        max_decimals=3,
        allow_zero=True,
    )

    dup = db.session.scalar(
        select(NguyenLieu).where(
            func.lower(NguyenLieu.tenNL) == cleaned_ten.lower(),
            NguyenLieu.maNL != ma_nl,
        )
    )
    if dup is not None:
        raise ValueError(f"Tên nguyên liệu '{cleaned_ten}' đã trùng với mặt hàng khác.")

    nl.tenNL = cleaned_ten
    nl.donVi = cleaned_don_vi
    nl.soLuongTon = so_luong_ton
    nl.mucTonToiThieu = muc_toi_thieu

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError(f"Tên nguyên liệu '{cleaned_ten}' đã tồn tại.") from exc

    return nl


def delete_nguyen_lieu(ma_nl: int) -> None:
    """Xóa nguyên liệu nếu chưa từng phát sinh trong phiếu nhập kho."""
    nl = db.session.get(NguyenLieu, ma_nl)
    if nl is None:
        raise LookupError("Không tìm thấy nguyên liệu cần xóa.")

    ref_count = db.session.scalar(
        select(func.count())
        .select_from(ChiTietPhieuNhap)
        .where(ChiTietPhieuNhap.maNL == ma_nl)
    )
    if ref_count and ref_count > 0:
        raise ValueError("Nguyên liệu đã có trong phiếu nhập, không thể xóa")

    try:
        db.session.delete(nl)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Nguyên liệu đã có trong phiếu nhập, không thể xóa") from exc


def _parse_ngay_nhap(ngay_nhap_raw: str | date | datetime | None) -> datetime:
    """Kiểm tra ngày nhập hợp lệ (mặc định hôm nay, không quá 1 ngày trong tương lai)."""
    today = date.today()
    max_date = today + timedelta(days=1)

    if ngay_nhap_raw is None or (isinstance(ngay_nhap_raw, str) and not ngay_nhap_raw.strip()):
        return datetime.now()

    if isinstance(ngay_nhap_raw, datetime):
        parsed_date = ngay_nhap_raw.date()
        result_dt = ngay_nhap_raw
    elif isinstance(ngay_nhap_raw, date):
        parsed_date = ngay_nhap_raw
        result_dt = datetime.combine(parsed_date, datetime.now().time().replace(microsecond=0))
    else:
        raw_str = ngay_nhap_raw.strip()
        try:
            parsed_date = date.fromisoformat(raw_str)
        except ValueError as exc:
            raise ValueError("Ngày nhập không đúng định dạng YYYY-MM-DD.") from exc
        now_time = datetime.now().time().replace(microsecond=0)
        result_dt = datetime.combine(parsed_date, now_time if parsed_date == today else time(8, 0, 0))

    if parsed_date > max_date:
        raise ValueError("Ngày nhập không được vượt quá 1 ngày trong tương lai.")
    if parsed_date.year < 2000:
        raise ValueError("Ngày nhập không hợp lệ.")

    return result_dt


def create_phieu_nhap_kho(
    ma_nguoi_lap: int,
    ngay_nhap_raw: str | date | datetime | None,
    lines_data: list[dict[str, Any]],
) -> PhieuNhapKho:
    """Tạo phiếu nhập kho và cộng tồn kho nguyên tử trong MỘT transaction.

    - Kiểm tra đầy đủ ở phía server: >= 1 dòng, maNL tồn tại, không trùng, SL > 0, đơn giá >= 0, ngày hợp lệ.
    - `donViNhap` luôn lấy từ `donVi` của nguyên liệu trong CSDL (bỏ qua mọi giá trị từ client).
    - Cộng tồn bằng câu lệnh SQL `UPDATE nguyenlieu SET soLuongTon = soLuongTon + :sl` để tránh race condition.
    """
    nguoi_lap = db.session.get(NguoiDung, ma_nguoi_lap)
    if nguoi_lap is None or nguoi_lap.vaiTro != VaiTro.ADMIN:
        raise PermissionError("Chỉ quản trị viên (ADMIN) mới được phép lập phiếu nhập kho.")

    ngay_nhap_dt = _parse_ngay_nhap(ngay_nhap_raw)

    if not lines_data:
        raise ValueError("Phiếu nhập kho phải có ít nhất 1 mặt hàng.")

    parsed_lines: list[tuple[int, Decimal, Decimal]] = []
    seen_ids: set[int] = set()

    for idx, line in enumerate(lines_data, start=1):
        raw_id = line.get("maNL")
        try:
            ma_nl = int(str(raw_id).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Dòng {idx}: Mã nguyên liệu không hợp lệ.") from exc

        if ma_nl in seen_ids:
            raise ValueError("Không được nhập trùng một nguyên liệu trên nhiều dòng trong cùng phiếu.")
        seen_ids.add(ma_nl)

        so_luong = parse_decimal_value(
            line.get("soLuong"),
            f"Số lượng (dòng {idx})",
            max_decimals=3,
            allow_zero=False,
        )

        raw_don_gia = line.get("donGiaNhap")
        if raw_don_gia is None or str(raw_don_gia).strip() == "":
            don_gia = Decimal("0.00")
        else:
            don_gia = parse_decimal_value(
                raw_don_gia,
                f"Đơn giá nhập (dòng {idx})",
                max_decimals=2,
                allow_zero=True,
            )

        parsed_lines.append((ma_nl, so_luong, don_gia))

    nl_rows = db.session.scalars(
        select(NguyenLieu).where(NguyenLieu.maNL.in_(seen_ids))
    ).all()
    nl_map = {nl.maNL: nl for nl in nl_rows}

    if len(nl_map) != len(seen_ids):
        missing = sorted(seen_ids - set(nl_map.keys()))
        raise ValueError(f"Nguyên liệu có mã {missing} không tồn tại trong hệ thống.")

    try:
        phieu = PhieuNhapKho(
            ngayNhap=ngay_nhap_dt,
            maNguoiLap=ma_nguoi_lap,
        )
        db.session.add(phieu)
        db.session.flush()

        for ma_nl, so_luong, don_gia in parsed_lines:
            nl_obj = nl_map[ma_nl]
            chi_tiet = ChiTietPhieuNhap(
                maPhieu=phieu.maPhieu,
                maNL=ma_nl,
                soLuong=so_luong,
                donGiaNhap=don_gia,
                donViNhap=nl_obj.donVi,
            )
            db.session.add(chi_tiet)

            db.session.execute(
                update(NguyenLieu)
                .where(NguyenLieu.maNL == ma_nl)
                .values(soLuongTon=NguyenLieu.soLuongTon + so_luong)
            )

        db.session.commit()
        db.session.expire_all()
        return db.session.get(PhieuNhapKho, phieu.maPhieu)
    except Exception:
        db.session.rollback()
        raise


def get_phieu_nhap_kho(ma_phieu: int) -> PhieuNhapKho | None:
    """Lấy thông tin phiếu nhập kho theo mã phiếu."""
    return db.session.get(PhieuNhapKho, ma_phieu)


def get_current_quy_dinh() -> QuyDinh | None:
    """Lấy bản ghi quy định hiện hành (bản ghi mới nhất)."""
    return db.session.scalar(select(QuyDinh).order_by(QuyDinh.maQD.desc()))


def get_quy_dinh_values() -> tuple[int | None, Decimal, int]:
    """Trả về (maQD, phiPhucVu %, soMonToiDa) hiện hành; mặc định (None, 5.00, 10) nếu chưa có."""
    qd = get_current_quy_dinh()
    if qd is None:
        return None, Decimal("5.00"), 10
    return qd.maQD, Decimal(str(qd.phiPhucVu)), int(qd.soMonToiDa)


def list_danh_muc() -> list[DanhMuc]:
    """Lấy danh sách tất cả danh mục thực đơn."""
    return list(db.session.scalars(select(DanhMuc).order_by(DanhMuc.maDM.asc())).all())


def list_active_mon_an(ma_dm: int | None = None, q: str | None = None) -> list[MonAn]:
    """Lấy danh sách món đang kinh doanh (active=1), hỗ trợ lọc danh mục và tìm kiếm ?q=."""
    stmt = select(MonAn).where(MonAn.active.is_(True))
    if ma_dm is not None:
        stmt = stmt.where(MonAn.maDM == ma_dm)
    keyword = (q or "").strip()
    if keyword:
        escaped = escape_like(keyword)
        stmt = stmt.where(
            func.lower(MonAn.tenMon).like(f"%{escaped.lower()}%", escape="\\")
        )
    stmt = stmt.order_by(MonAn.maDM.asc(), MonAn.maMon.asc())
    return list(db.session.scalars(stmt).all())


def inspect_and_clean_cart(
    raw_cart: dict[str, Any] | None,
) -> tuple[dict[str, int], list[str], dict[str, Any]]:
    """Đối chiếu giỏ hàng trong session với CSDL thực tế.

    - Tự động loại bỏ món không tồn tại hoặc đã bị ẩn (`active=0`), trả kèm danh sách thông báo.
    - Giá món LUÔN lấy từ CSDL.
    - Trả về: `(cleaned_cart_dict, removed_messages, cart_summary)`.
    """
    _, ty_le_phi, so_mon_toi_da = get_quy_dinh_values()
    if not raw_cart or not isinstance(raw_cart, dict):
        empty_summary = {
            "items": [],
            "tam_tinh": Decimal("0"),
            "ty_le_phi": ty_le_phi,
            "phi_phuc_vu": Decimal("0"),
            "tong_cong": Decimal("0"),
            "tong_so_luong": 0,
            "so_loai_mon": 0,
            "so_mon_toi_da": so_mon_toi_da,
        }
        return {}, [], empty_summary

    parsed_entries: list[tuple[int, int]] = []
    for k, v in raw_cart.items():
        try:
            ma_mon = int(k)
            qty = int(v)
        except (TypeError, ValueError):
            continue
        if qty >= 1:
            parsed_entries.append((ma_mon, min(qty, 99)))

    if not parsed_entries:
        empty_summary = {
            "items": [],
            "tam_tinh": Decimal("0"),
            "ty_le_phi": ty_le_phi,
            "phi_phuc_vu": Decimal("0"),
            "tong_cong": Decimal("0"),
            "tong_so_luong": 0,
            "so_loai_mon": 0,
            "so_mon_toi_da": so_mon_toi_da,
        }
        return {}, [], empty_summary

    mon_ids = [m_id for m_id, _ in parsed_entries]
    mon_rows = db.session.scalars(select(MonAn).where(MonAn.maMon.in_(mon_ids))).all()
    mon_map = {m.maMon: m for m in mon_rows}

    cleaned_cart: dict[str, int] = {}
    removed_messages: list[str] = []
    view_items: list[dict[str, Any]] = []

    for ma_mon, qty in parsed_entries:
        mon = mon_map.get(ma_mon)
        if mon is None:
            removed_messages.append(f"Một món trong giỏ (mã #{ma_mon}) không còn tồn tại và đã được bỏ khỏi giỏ.")
            continue
        if not mon.active:
            removed_messages.append(
                f"Món '{mon.tenMon}' hiện đã tạm ngưng phục vụ nên được tự động bỏ khỏi giỏ hàng."
            )
            continue

        cleaned_cart[str(ma_mon)] = qty
        don_gia = Decimal(str(mon.gia))
        thanh_tien = tinh_thanh_tien_dong(don_gia, qty)
        view_items.append(
            {
                "maMon": mon.maMon,
                "tenMon": mon.tenMon,
                "donViTinh": mon.donViTinh,
                "tenDM": mon.danh_muc.tenDM if mon.danh_muc else "",
                "gia": don_gia,
                "soLuong": qty,
                "thanhTien": thanh_tien,
            }
        )

    calc_pairs = [(row["gia"], row["soLuong"]) for row in view_items]
    tam_tinh = tinh_tong_tien_truoc_phi(calc_pairs) if calc_pairs else Decimal("0")
    phi_phuc_vu = tinh_phi_phuc_vu(tam_tinh, ty_le_phi) if calc_pairs else Decimal("0")
    tong_cong = tam_tinh + phi_phuc_vu

    summary = {
        "items": view_items,
        "tam_tinh": tam_tinh,
        "ty_le_phi": ty_le_phi,
        "phi_phuc_vu": phi_phuc_vu,
        "tong_cong": tong_cong,
        "tong_so_luong": sum(cleaned_cart.values()),
        "so_loai_mon": len(cleaned_cart),
        "so_mon_toi_da": so_mon_toi_da,
    }
    return cleaned_cart, removed_messages, summary


def add_item_to_cart(
    raw_cart: dict[str, Any] | None,
    ma_mon: int,
    so_luong_them: int = 1,
) -> tuple[dict[str, int], list[str], MonAn]:
    """Thêm món vào giỏ hàng session với đầy đủ kiểm tra quy định và giới hạn 1..99."""
    if so_luong_them < 1 or so_luong_them > 99:
        raise ValueError("Số lượng thêm vào giỏ phải từ 1 đến 99.")

    mon = db.session.get(MonAn, ma_mon)
    if mon is None or not mon.active:
        raise ValueError("Món ăn không tồn tại hoặc hiện đã ngừng phục vụ.")

    cleaned_cart, removed_msgs, summary = inspect_and_clean_cart(raw_cart)
    so_mon_toi_da = summary["so_mon_toi_da"]
    key = str(ma_mon)

    if key not in cleaned_cart and len(cleaned_cart) >= so_mon_toi_da:
        raise ValueError(f"Mỗi đơn chỉ được tối đa {so_mon_toi_da} món")

    new_qty = cleaned_cart.get(key, 0) + so_luong_them
    if new_qty > 99:
        raise ValueError("Số lượng mỗi món trong giỏ tối đa là 99.")

    cleaned_cart[key] = new_qty
    return cleaned_cart, removed_msgs, mon


def update_cart_item_quantity(
    raw_cart: dict[str, Any] | None,
    ma_mon: int,
    *,
    action: str | None = None,
    so_luong_moi: int | None = None,
) -> tuple[dict[str, int], list[str]]:
    """Cập nhật số lượng 1 món trong giỏ (tăng/giảm hoặc đặt trực tiếp trong khoảng 1..99)."""
    cleaned_cart, removed_msgs, _ = inspect_and_clean_cart(raw_cart)
    key = str(ma_mon)

    if key not in cleaned_cart:
        if removed_msgs:
            return cleaned_cart, removed_msgs
        raise ValueError("Món ăn không có trong giỏ hàng.")

    current_qty = cleaned_cart[key]
    if action == "inc":
        target_qty = current_qty + 1
    elif action == "dec":
        target_qty = current_qty - 1
    elif so_luong_moi is not None:
        target_qty = so_luong_moi
    else:
        raise ValueError("Yêu cầu cập nhật số lượng không hợp lệ.")

    if target_qty < 1 or target_qty > 99:
        raise ValueError("Số lượng mỗi món phải nằm trong khoảng từ 1 đến 99.")

    cleaned_cart[key] = target_qty
    return cleaned_cart, removed_msgs


def remove_cart_item(
    raw_cart: dict[str, Any] | None,
    ma_mon: int,
) -> tuple[dict[str, int], list[str]]:
    """Xóa một món khỏi giỏ hàng."""
    cleaned_cart, removed_msgs, _ = inspect_and_clean_cart(raw_cart)
    cleaned_cart.pop(str(ma_mon), None)
    return cleaned_cart, removed_msgs


class HiddenCartItemsError(ValueError):
    """Ngoại lệ khi giỏ hàng có món vừa bị ẩn trước thời điểm thanh toán."""

    def __init__(self, message: str, cleaned_cart: dict[str, int], removed_messages: list[str]):
        super().__init__(message)
        self.cleaned_cart = cleaned_cart
        self.removed_messages = removed_messages


def checkout_online_cart(ma_kh: int, raw_cart: dict[str, Any] | None) -> HoaDon:
    """Thanh toán giả lập đơn hàng ONLINE trong MỘT transaction.

    - Kiểm tra lại khách hàng, giỏ hàng, trạng thái món active=1, quy định số món tối đa và giá từ DB.
    - Tạo HoaDon (kenhBan=ONLINE, trangThai=DA_THANH_TOAN, maKH=ma_kh, maNV=None, maThuNgan=None).
    - Lưu ChiTietHoaDon với donGia chốt theo giá hiện tại trong DB.
    """
    khach = db.session.get(NguoiDung, ma_kh)
    if khach is None or khach.vaiTro != VaiTro.KHACH_HANG or not khach.is_active:
        raise PermissionError("Chỉ tài khoản khách hàng đang hoạt động mới được đặt món.")

    if not raw_cart or not isinstance(raw_cart, dict):
        raise ValueError("Giỏ hàng của bạn đang trống.")

    cleaned_cart, removed_msgs, summary = inspect_and_clean_cart(raw_cart)
    if removed_msgs:
        raise HiddenCartItemsError(
            "Một số món trong giỏ vừa ngừng phục vụ và đã được cập nhật lại. Vui lòng kiểm tra giỏ hàng.",
            cleaned_cart=cleaned_cart,
            removed_messages=removed_msgs,
        )

    items = summary["items"]
    if not items:
        raise ValueError("Giỏ hàng của bạn đang trống.")

    ma_qd, ty_le_phi, so_mon_toi_da = get_quy_dinh_values()
    if len(items) > so_mon_toi_da:
        raise ValueError(f"Mỗi đơn chỉ được tối đa {so_mon_toi_da} món")

    try:
        hoa_don = HoaDon(
            ngayLap=datetime.now(),
            kenhBan=KenhBan.ONLINE,
            trangThai=TrangThaiHoaDon.DA_THANH_TOAN,
            phiPhucVu=ty_le_phi,
            maQD=ma_qd,
            maNV=None,
            maThuNgan=None,
            maKH=ma_kh,
        )
        db.session.add(hoa_don)
        db.session.flush()

        for row in items:
            qty = int(row["soLuong"])
            if qty < 1 or qty > 99:
                raise ValueError("Số lượng mỗi món phải từ 1 đến 99.")

            mon_db = db.session.get(MonAn, row["maMon"])
            if mon_db is None or not mon_db.active:
                raise ValueError("Có món trong giỏ vừa ngừng phục vụ, vui lòng thử lại.")

            ct = ChiTietHoaDon(
                maHD=hoa_don.maHD,
                maMon=mon_db.maMon,
                soLuong=qty,
                donGia=Decimal(str(mon_db.gia)),
            )
            db.session.add(ct)

        db.session.commit()
        return hoa_don
    except Exception:
        db.session.rollback()
        raise


def list_customer_orders(ma_kh: int) -> list[HoaDon]:
    """Lấy danh sách hóa đơn của một khách hàng (mới nhất lên đầu)."""
    stmt = (
        select(HoaDon)
        .where(HoaDon.maKH == ma_kh)
        .order_by(HoaDon.ngayLap.desc(), HoaDon.maHD.desc())
    )
    return list(db.session.scalars(stmt).all())


def get_customer_order_detail(ma_hd: int, ma_kh: int) -> HoaDon | None:
    """Lấy chi tiết đơn hàng của đúng chủ đơn; trả về None nếu không tồn tại hoặc thuộc khách khác."""
    stmt = select(HoaDon).where(HoaDon.maHD == ma_hd, HoaDon.maKH == ma_kh)
    return db.session.scalar(stmt)
