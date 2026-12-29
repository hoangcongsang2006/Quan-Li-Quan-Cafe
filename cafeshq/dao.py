import json
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.exc import IntegrityError

from cafeshq import BASE_DIR, build_mysql_uri, db, get_configured_db_name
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

ROLE_CLASS_MAP = {
    VaiTro.ADMIN: Admin,
    VaiTro.NHAN_VIEN: NhanVien,
    VaiTro.THU_NGAN: ThuNgan,
    VaiTro.KHACH_HANG: KhachHang,
}


def _to_decimal(value, label="Giá trị"):
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} không hợp lệ.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{label} phải là số hợp lệ.") from exc
    if not dec.is_finite():
        raise ValueError(f"{label} phải là số hữu hạn.")
    return dec


def tinh_thanh_tien_dong(don_gia, so_luong):
    gia = _to_decimal(don_gia, "Đơn giá")
    sl = _to_decimal(so_luong, "Số lượng")
    if sl <= 0:
        raise ValueError("Số lượng phải lớn hơn 0.")
    if gia < 0:
        raise ValueError("Đơn giá không được âm.")
    return (gia * sl).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _extract_gia_va_so_luong(item):
    if hasattr(item, "donGia") and hasattr(item, "soLuong"):
        return item.donGia, item.soLuong
    if isinstance(item, dict):
        for k_gia, k_sl in (("donGia", "soLuong"), ("gia", "so_luong"), ("don_gia", "so_luong")):
            if k_gia in item and k_sl in item:
                return item[k_gia], item[k_sl]
    if isinstance(item, (tuple, list)) and len(item) == 2:
        return item[0], item[1]
    raise ValueError("Dòng chi tiết tính tiền không đúng định dạng.")


def tinh_tong_tien_truoc_phi(items):
    tong = sum((tinh_thanh_tien_dong(*_extract_gia_va_so_luong(item)) for item in items), Decimal("0"))
    return tong.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def tinh_phi_phuc_vu(tong_truoc_phi, ty_le_phan_tram):
    tong = _to_decimal(tong_truoc_phi, "Tổng tiền trước phí")
    ty_le = _to_decimal(ty_le_phan_tram, "Tỷ lệ phí phục vụ")
    if tong < 0:
        raise ValueError("Tổng tiền trước phí không được âm.")
    if ty_le < 0 or ty_le > 100:
        raise ValueError("Tỷ lệ phí phục vụ phải nằm trong khoảng từ 0 đến 100.")
    return ((tong * ty_le) / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def tinh_tong_thanh_toan(items, ty_le_phan_tram=Decimal("0")):
    truoc_phi = tinh_tong_tien_truoc_phi(items)
    return truoc_phi + tinh_phi_phuc_vu(truoc_phi, ty_le_phan_tram)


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


def get_active_user_by_id(user_id):
    try:
        user = db.session.get(NguoiDung, int(user_id))
    except (TypeError, ValueError):
        return None
    return user if user and user.is_active else None


def authenticate_user(ten_dang_nhap, mat_khau):
    username = (ten_dang_nhap or "").strip()
    if not username:
        return None
    user = db.session.scalar(select(NguoiDung).where(NguoiDung.tenDangNhap == username))
    if not user or not user.check_password(mat_khau or "") or not user.is_active:
        return None
    return user


def get_user_by_email(email):
    cleaned = (email or "").strip()
    if not cleaned:
        return None
    user = db.session.scalar(select(NguoiDung).where(func.lower(NguoiDung.email) == cleaned.lower()))
    return user if user and user.is_active else None


_PROFILE_COLS_READY = False


def ensure_profile_columns():
    global _PROFILE_COLS_READY
    if _PROFILE_COLS_READY:
        return
    try:
        with db.engine.begin() as conn:
            existing = {row[0] for row in conn.exec_driver_sql("SHOW COLUMNS FROM nguoidung").fetchall()}
            for col_name, col_def in (
                ("hoTen", "VARCHAR(120) NULL"),
                ("diaChi", "VARCHAR(255) NULL"),
                ("avatar", "VARCHAR(300) NULL"),
            ):
                if col_name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE nguoidung ADD COLUMN {col_name} {col_def}")
        _PROFILE_COLS_READY = True
    except Exception:
        pass


def update_user_password(ma_nd, new_password):
    raw_pw = new_password or ""
    if len(raw_pw) < 8:
        raise ValueError("Mật khẩu phải có ít nhất 8 ký tự.")
    user = db.session.get(NguoiDung, int(ma_nd))
    if user is None:
        raise LookupError("Người dùng không tồn tại.")
    user.set_password(raw_pw)
    db.session.commit()
    return user


def update_user_profile(ma_nd, ho_ten=None, email=None, dia_chi=None, so_dien_thoai=None):
    user = db.session.get(NguoiDung, int(ma_nd))
    if user is None:
        raise LookupError("Người dùng không tồn tại.")

    cleaned_name = (ho_ten or "").strip() or None
    cleaned_email = (email or "").strip() or None
    cleaned_addr = (dia_chi or "").strip() or None
    cleaned_phone = (so_dien_thoai or "").strip() or None

    if cleaned_name and len(cleaned_name) > 120:
        raise ValueError("Họ và tên tối đa 120 ký tự.")
    if cleaned_email:
        if len(cleaned_email) > 150 or not EMAIL_PATTERN.fullmatch(cleaned_email):
            raise ValueError("Địa chỉ email không hợp lệ.")
        dup = db.session.scalar(
            select(NguoiDung).where(
                func.lower(NguoiDung.email) == cleaned_email.lower(),
                NguoiDung.maND != user.maND,
            )
        )
        if dup is not None:
            raise ValueError("Email này đã được sử dụng bởi tài khoản khác.")
    if cleaned_addr and len(cleaned_addr) > 255:
        raise ValueError("Địa chỉ tối đa 255 ký tự.")
    if cleaned_phone and len(cleaned_phone) > 20:
        raise ValueError("Số điện thoại tối đa 20 ký tự.")

    user.hoTen = cleaned_name
    user.email = cleaned_email
    user.diaChi = cleaned_addr
    user.soDienThoai = cleaned_phone
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Email này đã tồn tại trong hệ thống.") from exc
    return user


def update_user_avatar(ma_nd, avatar_url):
    user = db.session.get(NguoiDung, int(ma_nd))
    if user is None:
        raise LookupError("Người dùng không tồn tại.")
    user.avatar = avatar_url
    db.session.commit()
    return user


def register_customer(ten_dang_nhap, mat_khau, xac_nhan_mat_khau, email=None, so_dien_thoai=None):
    username = (ten_dang_nhap or "").strip()
    cleaned_email = (email or "").strip() or None
    cleaned_phone = (so_dien_thoai or "").strip() or None
    raw_pw = mat_khau or ""

    if not (3 <= len(username) <= 100) or " " in username:
        raise ValueError("Tên đăng nhập phải từ 3 đến 100 ký tự và không chứa khoảng trắng.")
    if cleaned_email and (len(cleaned_email) > 150 or not EMAIL_PATTERN.fullmatch(cleaned_email)):
        raise ValueError("Địa chỉ email không hợp lệ.")
    if len(raw_pw) < 8:
        raise ValueError("Mật khẩu phải có ít nhất 8 ký tự.")
    if raw_pw != (xac_nhan_mat_khau or ""):
        raise ValueError("Mật khẩu nhập lại không khớp.")
    if db.session.scalar(select(NguoiDung).where(func.lower(NguoiDung.tenDangNhap) == username.lower())):
        raise ValueError("Tên đăng nhập này đã được sử dụng.")
    if cleaned_email and db.session.scalar(select(NguoiDung).where(func.lower(NguoiDung.email) == cleaned_email.lower())):
        raise ValueError("Email này đã được đăng ký cho một tài khoản khác.")

    khach = KhachHang(tenDangNhap=username, email=cleaned_email, soDienThoai=cleaned_phone, active=True)
    khach.set_password(raw_pw)
    try:
        db.session.add(khach)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Tên đăng nhập hoặc email đã tồn tại trong hệ thống.") from exc
    return khach


def escape_like(keyword):
    return keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def parse_decimal_value(raw_value, label, *, max_decimals=3, allow_zero=True):
    dec = _to_decimal(raw_value, label)
    if (allow_zero and dec < 0) or (not allow_zero and dec <= 0):
        raise ValueError(f"{label} phải {'lớn hơn hoặc bằng' if allow_zero else 'lớn hơn'} 0.")
    exp = dec.normalize().as_tuple().exponent
    if isinstance(exp, int) and exp < -max_decimals:
        raise ValueError(f"{label} chỉ được phép tối đa {max_decimals} chữ số thập phân.")
    return dec.quantize(Decimal("1") if max_decimals == 0 else Decimal(10) ** -max_decimals)


def list_nguyen_lieu(q=None):
    stmt = select(NguyenLieu)
    keyword = (q or "").strip()
    if keyword:
        stmt = stmt.where(func.lower(NguyenLieu.tenNL).like(f"%{escape_like(keyword).lower()}%", escape="\\"))
    return list(db.session.scalars(stmt.order_by(NguyenLieu.maNL.asc())).all())


def count_nguyen_lieu_sap_het():
    stmt = select(func.count(NguyenLieu.maNL)).where(NguyenLieu.soLuongTon < NguyenLieu.mucTonToiThieu)
    return int(db.session.scalar(stmt) or 0)


def _validate_nl_fields(ten_nl, don_vi):
    cleaned_ten = (ten_nl or "").strip()
    cleaned_don_vi = (don_vi or "").strip()
    if not cleaned_ten or len(cleaned_ten) > 120:
        raise ValueError("Tên nguyên liệu không được để trống và tối đa 120 ký tự.")
    if not cleaned_don_vi or len(cleaned_don_vi) > 50:
        raise ValueError("Đơn vị tính không được để trống và tối đa 50 ký tự.")
    return cleaned_ten, cleaned_don_vi


def create_nguyen_lieu(ten_nl, don_vi, muc_ton_toi_thieu_raw="5", so_luong_ton_raw="0"):
    cleaned_ten, cleaned_don_vi = _validate_nl_fields(ten_nl, don_vi)
    so_luong_ton = parse_decimal_value(so_luong_ton_raw, "Số lượng tồn")
    muc_str = str(muc_ton_toi_thieu_raw).strip()
    muc_toi_thieu = parse_decimal_value(muc_str if muc_str else "0", "Mức tồn tối thiểu")
    if db.session.scalar(select(NguyenLieu).where(func.lower(NguyenLieu.tenNL) == cleaned_ten.lower())):
        raise ValueError(f"Nguyên liệu '{cleaned_ten}' đã tồn tại.")
    nl = NguyenLieu(tenNL=cleaned_ten, donVi=cleaned_don_vi, soLuongTon=so_luong_ton, mucTonToiThieu=muc_toi_thieu)
    try:
        db.session.add(nl)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError(f"Nguyên liệu '{cleaned_ten}' đã tồn tại.") from exc
    return nl


def update_nguyen_lieu(ma_nl, ten_nl, don_vi, so_luong_ton_raw, muc_ton_toi_thieu_raw):
    nl = db.session.get(NguyenLieu, ma_nl)
    if nl is None:
        raise LookupError("Không tìm thấy nguyên liệu cần sửa.")
    cleaned_ten, cleaned_don_vi = _validate_nl_fields(ten_nl, don_vi)
    so_luong_ton = parse_decimal_value(so_luong_ton_raw, "Số lượng tồn")
    muc_toi_thieu = parse_decimal_value(muc_ton_toi_thieu_raw, "Mức tồn tối thiểu")
    dup = db.session.scalar(select(NguyenLieu).where(func.lower(NguyenLieu.tenNL) == cleaned_ten.lower(), NguyenLieu.maNL != ma_nl))
    if dup:
        raise ValueError(f"Tên nguyên liệu '{cleaned_ten}' đã trùng với mặt hàng khác.")
    nl.tenNL, nl.donVi, nl.soLuongTon, nl.mucTonToiThieu = cleaned_ten, cleaned_don_vi, so_luong_ton, muc_toi_thieu
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError(f"Tên nguyên liệu '{cleaned_ten}' đã tồn tại.") from exc
    return nl


def delete_nguyen_lieu(ma_nl):
    nl = db.session.get(NguyenLieu, ma_nl)
    if nl is None:
        raise LookupError("Không tìm thấy nguyên liệu cần xóa.")
    if db.session.scalar(select(func.count()).select_from(ChiTietPhieuNhap).where(ChiTietPhieuNhap.maNL == ma_nl)):
        raise ValueError("Nguyên liệu đã có trong phiếu nhập, không thể xóa")
    try:
        db.session.delete(nl)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Nguyên liệu đã có trong phiếu nhập, không thể xóa") from exc


def _parse_ngay_nhap(ngay_nhap_raw):
    if not ngay_nhap_raw or (isinstance(ngay_nhap_raw, str) and not ngay_nhap_raw.strip()):
        return datetime.now()
    try:
        dt = ngay_nhap_raw if isinstance(ngay_nhap_raw, datetime) else datetime.fromisoformat(str(ngay_nhap_raw).strip())
    except ValueError as exc:
        raise ValueError("Ngày nhập không đúng định dạng YYYY-MM-DD.") from exc
    if dt.date() > date.today() + timedelta(days=1):
        raise ValueError("Ngày nhập không được vượt quá 1 ngày trong tương lai.")
    if dt.year < 2000:
        raise ValueError("Ngày nhập không hợp lệ.")
    if isinstance(ngay_nhap_raw, str) and "T" not in ngay_nhap_raw and " " not in ngay_nhap_raw.strip():
        dt = datetime.combine(dt.date(), datetime.now().time().replace(microsecond=0) if dt.date() == date.today() else time(8, 0, 0))
    return dt


def create_phieu_nhap_kho(ma_nguoi_lap, ngay_nhap_raw, lines_data):
    nguoi_lap = db.session.get(NguoiDung, ma_nguoi_lap)
    if nguoi_lap is None or nguoi_lap.vaiTro != VaiTro.ADMIN:
        raise PermissionError("Chỉ quản trị viên (ADMIN) mới được phép lập phiếu nhập kho.")
    ngay_nhap_dt = _parse_ngay_nhap(ngay_nhap_raw)
    if not lines_data:
        raise ValueError("Phiếu nhập kho phải có ít nhất 1 mặt hàng.")

    parsed_lines, seen_ids = [], set()
    for idx, line in enumerate(lines_data, start=1):
        try:
            ma_nl = int(str(line.get("maNL")).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Dòng {idx}: Mã nguyên liệu không hợp lệ.") from exc
        if ma_nl in seen_ids:
            raise ValueError("Không được nhập trùng một nguyên liệu trên nhiều dòng trong cùng phiếu.")
        seen_ids.add(ma_nl)
        so_luong = parse_decimal_value(line.get("soLuong"), f"Số lượng (dòng {idx})", max_decimals=3, allow_zero=False)
        raw_gia = line.get("donGiaNhap")
        don_gia = Decimal("0.00") if raw_gia is None or str(raw_gia).strip() == "" else parse_decimal_value(raw_gia, f"Đơn giá nhập (dòng {idx})", max_decimals=2)
        parsed_lines.append((ma_nl, so_luong, don_gia))

    nl_map = {nl.maNL: nl for nl in db.session.scalars(select(NguyenLieu).where(NguyenLieu.maNL.in_(seen_ids))).all()}
    if len(nl_map) != len(seen_ids):
        missing = sorted(seen_ids - set(nl_map.keys()))
        raise ValueError(f"Nguyên liệu có mã {missing} không tồn tại trong hệ thống.")

    try:
        phieu = PhieuNhapKho(ngayNhap=ngay_nhap_dt, maNguoiLap=ma_nguoi_lap)
        db.session.add(phieu)
        db.session.flush()
        for ma_nl, so_luong, don_gia in parsed_lines:
            db.session.add(ChiTietPhieuNhap(maPhieu=phieu.maPhieu, maNL=ma_nl, soLuong=so_luong, donGiaNhap=don_gia, donViNhap=nl_map[ma_nl].donVi))
            db.session.execute(update(NguyenLieu).where(NguyenLieu.maNL == ma_nl).values(soLuongTon=NguyenLieu.soLuongTon + so_luong))
        db.session.commit()
        db.session.expire_all()
        return db.session.get(PhieuNhapKho, phieu.maPhieu)
    except Exception:
        db.session.rollback()
        raise


def get_phieu_nhap_kho(ma_phieu):
    return db.session.get(PhieuNhapKho, ma_phieu)


def get_current_quy_dinh():
    return db.session.scalar(select(QuyDinh).order_by(QuyDinh.maQD.desc()))


def get_quy_dinh_values():
    qd = get_current_quy_dinh()
    if qd is None:
        return None, Decimal("5.00"), 10
    return qd.maQD, Decimal(str(qd.phiPhucVu)), int(qd.soMonToiDa)


def list_danh_muc():
    return list(db.session.scalars(select(DanhMuc).order_by(DanhMuc.maDM.asc())).all())


def list_active_mon_an(ma_dm=None, q=None):
    stmt = select(MonAn).where(MonAn.active.is_(True))
    if ma_dm is not None:
        stmt = stmt.where(MonAn.maDM == ma_dm)
    keyword = (q or "").strip()
    if keyword:
        stmt = stmt.where(func.lower(MonAn.tenMon).like(f"%{escape_like(keyword).lower()}%", escape="\\"))
    return list(db.session.scalars(stmt.order_by(MonAn.maDM.asc(), MonAn.maMon.asc())).all())


def inspect_and_clean_cart(raw_cart):
    _, ty_le_phi, so_mon_toi_da = get_quy_dinh_values()
    summary = {
        "items": [], "tam_tinh": Decimal("0"), "ty_le_phi": ty_le_phi,
        "phi_phuc_vu": Decimal("0"), "tong_cong": Decimal("0"),
        "tong_so_luong": 0, "so_loai_mon": 0, "so_mon_toi_da": so_mon_toi_da,
    }
    if not raw_cart or not isinstance(raw_cart, dict):
        return {}, [], summary

    entries = []
    for k, v in raw_cart.items():
        try:
            ma_mon, qty = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if qty >= 1:
            entries.append((ma_mon, min(qty, 99)))
    if not entries:
        return {}, [], summary

    mon_map = {m.maMon: m for m in db.session.scalars(select(MonAn).where(MonAn.maMon.in_([m for m, _ in entries]))).all()}
    cleaned, removed, view_items = {}, [], []
    for ma_mon, qty in entries:
        mon = mon_map.get(ma_mon)
        if mon is None:
            removed.append(f"Một món trong giỏ (mã #{ma_mon}) không còn tồn tại và đã được bỏ khỏi giỏ.")
            continue
        if not mon.active:
            removed.append(f"Món '{mon.tenMon}' hiện đã tạm ngưng phục vụ nên được tự động bỏ khỏi giỏ hàng.")
            continue
        cleaned[str(ma_mon)] = qty
        don_gia = Decimal(str(mon.gia))
        view_items.append({
            "maMon": mon.maMon, "tenMon": mon.tenMon, "donViTinh": mon.donViTinh,
            "tenDM": mon.danh_muc.tenDM if mon.danh_muc else "",
            "gia": don_gia, "soLuong": qty, "thanhTien": tinh_thanh_tien_dong(don_gia, qty),
        })

    if view_items:
        pairs = [(r["gia"], r["soLuong"]) for r in view_items]
        tam_tinh = tinh_tong_tien_truoc_phi(pairs)
        phi_phuc_vu = tinh_phi_phuc_vu(tam_tinh, ty_le_phi)
        summary.update({
            "items": view_items, "tam_tinh": tam_tinh, "phi_phuc_vu": phi_phuc_vu,
            "tong_cong": tam_tinh + phi_phuc_vu, "tong_so_luong": sum(cleaned.values()),
            "so_loai_mon": len(cleaned),
        })
    return cleaned, removed, summary


def add_item_to_cart(raw_cart, ma_mon, so_luong_them=1):
    if so_luong_them < 1 or so_luong_them > 99:
        raise ValueError("Số lượng thêm vào giỏ phải từ 1 đến 99.")
    mon = db.session.get(MonAn, ma_mon)
    if mon is None or not mon.active:
        raise ValueError("Món ăn không tồn tại hoặc hiện đã ngừng phục vụ.")
    cleaned, removed, summary = inspect_and_clean_cart(raw_cart)
    key = str(ma_mon)
    if key not in cleaned and len(cleaned) >= summary["so_mon_toi_da"]:
        raise ValueError(f"Mỗi đơn chỉ được tối đa {summary['so_mon_toi_da']} món")
    new_qty = cleaned.get(key, 0) + so_luong_them
    if new_qty > 99:
        raise ValueError("Số lượng mỗi món trong giỏ tối đa là 99.")
    cleaned[key] = new_qty
    return cleaned, removed, mon


def update_cart_item_quantity(raw_cart, ma_mon, *, action=None, so_luong_moi=None):
    cleaned, removed, _ = inspect_and_clean_cart(raw_cart)
    key = str(ma_mon)
    if key not in cleaned:
        if removed:
            return cleaned, removed
        raise ValueError("Món ăn không có trong giỏ hàng.")
    cur = cleaned[key]
    target = cur + 1 if action == "inc" else (cur - 1 if action == "dec" else so_luong_moi)
    if target is None:
        raise ValueError("Yêu cầu cập nhật số lượng không hợp lệ.")
    if target < 1 or target > 99:
        raise ValueError("Số lượng mỗi món phải nằm trong khoảng từ 1 đến 99.")
    cleaned[key] = target
    return cleaned, removed


def remove_cart_item(raw_cart, ma_mon):
    cleaned, removed, _ = inspect_and_clean_cart(raw_cart)
    cleaned.pop(str(ma_mon), None)
    return cleaned, removed


class HiddenCartItemsError(ValueError):
    def __init__(self, message, cleaned_cart, removed_messages):
        super().__init__(message)
        self.cleaned_cart = cleaned_cart
        self.removed_messages = removed_messages


def checkout_online_cart(ma_kh, raw_cart):
    khach = db.session.get(NguoiDung, ma_kh)
    if khach is None or khach.vaiTro != VaiTro.KHACH_HANG or not khach.is_active:
        raise PermissionError("Chỉ tài khoản khách hàng đang hoạt động mới được đặt món.")
    cleaned, removed, summary = inspect_and_clean_cart(raw_cart)
    if removed:
        raise HiddenCartItemsError(
            "Một số món trong giỏ vừa ngừng phục vụ và đã được cập nhật lại. Vui lòng kiểm tra giỏ hàng.",
            cleaned_cart=cleaned,
            removed_messages=removed,
        )
    items = summary["items"]
    if not items:
        raise ValueError("Giỏ hàng của bạn đang trống.")
    ma_qd, ty_le_phi, so_mon_toi_da = get_quy_dinh_values()
    if len(items) > so_mon_toi_da:
        raise ValueError(f"Mỗi đơn chỉ được tối đa {so_mon_toi_da} món")

    try:
        hoa_don = HoaDon(
            ngayLap=datetime.now(), kenhBan=KenhBan.ONLINE, trangThai=TrangThaiHoaDon.DA_THANH_TOAN,
            phiPhucVu=ty_le_phi, maQD=ma_qd, maNV=None, maThuNgan=None, maKH=ma_kh,
        )
        db.session.add(hoa_don)
        db.session.flush()
        for row in items:
            mon_db = db.session.get(MonAn, row["maMon"])
            if mon_db is None or not mon_db.active:
                raise ValueError("Có món trong giỏ vừa ngừng phục vụ, vui lòng thử lại.")
            db.session.add(ChiTietHoaDon(maHD=hoa_don.maHD, maMon=mon_db.maMon, soLuong=int(row["soLuong"]), donGia=Decimal(str(mon_db.gia))))
        db.session.commit()
        return hoa_don
    except Exception:
        db.session.rollback()
        raise


def list_customer_orders(ma_kh):
    return list(db.session.scalars(select(HoaDon).where(HoaDon.maKH == ma_kh).order_by(HoaDon.ngayLap.desc(), HoaDon.maHD.desc())).all())


def get_customer_order_detail(ma_hd, ma_kh):
    return db.session.scalar(select(HoaDon).where(HoaDon.maHD == ma_hd, HoaDon.maKH == ma_kh))
