"""Điểm vào ứng dụng Quản lý quán Cafe: python -m cafeapp.index (hoặc chạy trực tiếp index.py trên PyCharm)."""

import logging
import os
import random
import sys
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import click
from flask import abort, flash, jsonify, redirect, render_template, render_template_string, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from cafeapp import BASE_DIR, app, db, get_configured_db_name, login
from cafeapp import admin as _admin_registration  # noqa: F401
from cafeapp import dao, email_service
from cafeapp.decorators import anonymous_user, get_default_redirect_for_user, is_safe_next_url, role_required
from cafeapp.models import TrangThaiHoaDon, VaiTro

logger = logging.getLogger(__name__)
CART_SESSION_KEY = "cart"
GENERIC_LOGIN_ERROR = "Tên đăng nhập hoặc mật khẩu không đúng."
ALLOWED_AVATAR_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
MAX_AVATAR_BYTES = 5 * 1024 * 1024


@app.before_request
def _ensure_db_extensions():
    if not app.config.get("TESTING"):
        dao.ensure_schema_extensions()


@login.user_loader
def load_user(user_id):
    return dao.get_active_user_by_id(user_id)


@app.template_filter("vnd")
def format_vnd(value):
    try:
        return f"{int(Decimal(str(value)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)):,}đ"
    except (InvalidOperation, ValueError, TypeError):
        return "0đ"


@app.template_filter("qty")
def format_qty(value):
    try:
        text = format(Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP).normalize(), "f")
        return text if "." in text else text + ".0"
    except (InvalidOperation, ValueError, TypeError):
        return "0.0"


@app.template_filter("qty_input")
def format_qty_input(value):
    try:
        return format(Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP).normalize(), "f")
    except (InvalidOperation, ValueError, TypeError):
        return "0"


@app.template_filter("pct")
def format_pct(value):
    try:
        return format(Decimal(str(value)).normalize(), "f")
    except (InvalidOperation, ValueError, TypeError):
        return "0"


def _get_cart():
    cart = session.get(CART_SESSION_KEY)
    return cart if isinstance(cart, dict) else {}


def _save_cart(cart):
    if cart:
        session[CART_SESSION_KEY] = {str(k): int(v) for k, v in cart.items()}
    else:
        session.pop(CART_SESSION_KEY, None)
    session.modified = True


def _redirect_back(default_endpoint="menu"):
    target = request.form.get("next", "")
    return redirect(target if is_safe_next_url(target) else url_for(default_endpoint))


@app.context_processor
def inject_globals():
    cart_count = 0
    if current_user.is_authenticated and current_user.vaiTro == VaiTro.KHACH_HANG:
        for qty in _get_cart().values():
            try:
                cart_count += max(int(qty), 0)
            except (TypeError, ValueError):
                continue
    return {"cart_count": cart_count, "VaiTro": VaiTro, "TrangThaiHoaDon": TrangThaiHoaDon}


@app.after_request
def set_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


ERROR_TEMPLATE = """{% extends 'layout/base.html' %}
{% block title %}Lỗi {{ code }} - CAFE SHQ{% endblock %}
{% block content %}
<div class="container py-5">
  <div class="error-box text-center mx-auto">
    <div class="error-code">{{ code }}</div>
    <h1 class="h4 brand-heading mt-2">{{ title }}</h1>
    <p class="text-muted mb-4">{{ message }}</p>
    <a href="{{ url_for('index') }}" class="btn btn-cafe">Về trang chủ</a>
  </div>
</div>
{% endblock %}"""


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(405)
def handle_http_error(err):
    code = getattr(err, "code", 400) or 400
    messages = {
        400: ("Yêu cầu không hợp lệ", "Yêu cầu không hợp lệ. Vui lòng tải lại trang và thử lại."),
        403: ("Không có quyền truy cập", "Tài khoản của bạn không có quyền truy cập chức năng này."),
        404: ("Không tìm thấy trang", "Trang hoặc dữ liệu bạn yêu cầu không tồn tại."),
        405: ("Phương thức không được hỗ trợ", "Thao tác này không được phép bằng phương thức hiện tại."),
    }
    title, msg = messages.get(code, ("Đã có lỗi xảy ra", "Vui lòng thử lại sau."))
    return render_template_string(ERROR_TEMPLATE, code=code, title=title, message=msg), code


@app.errorhandler(500)
def handle_500(_err):
    db.session.rollback()
    return render_template_string(ERROR_TEMPLATE, code=500, title="Lỗi hệ thống", message="Đã xảy ra lỗi không mong muốn. Vui lòng thử lại sau."), 500


@app.route("/")
def index():
    try:
        mon_noi_bats = dao.list_active_mon_an()[:4]
    except SQLAlchemyError:
        db.session.rollback()
        mon_noi_bats = []
    return render_template("index.html", mon_noi_bats=mon_noi_bats)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact")
def contact():
    return render_template("contact.html")


@app.route("/profile", methods=["GET", "POST"])
@app.route("/user-profile", methods=["GET", "POST"])
@login_required
def user_profile():
    if request.method == "POST":
        ho_ten = request.form.get("name") if "name" in request.form else request.form.get("hoTen")
        email = request.form.get("email")
        dia_chi = request.form.get("address") if "address" in request.form else request.form.get("diaChi")
        so_dt = request.form.get("phone") if "phone" in request.form else request.form.get("soDienThoai")
        try:
            dao.update_user_profile(
                current_user.maND,
                ho_ten=ho_ten,
                email=email,
                dia_chi=dia_chi,
                so_dien_thoai=so_dt,
            )
            flash("Cập nhật thông tin thành công!", "success")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        except SQLAlchemyError:
            db.session.rollback()
            flash("Cập nhật thất bại do lỗi hệ thống!", "danger")
        return redirect(url_for("user_profile"))

    return render_template("profile.html")


@app.route("/api/user/avatar", methods=["PATCH", "POST"])
@app.route("/api/student/avatar", methods=["PATCH", "POST"])
@login_required
def update_avatar():
    file = request.files.get("avatar")
    if not file or not file.filename:
        return jsonify({"err_msg": "Vui lòng chọn một file hình ảnh."}), 400

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_AVATAR_EXTS:
        return jsonify({"err_msg": "Chỉ hỗ trợ định dạng ảnh PNG, JPG, WEBP, GIF, AVIF."}), 400

    data = file.read(MAX_AVATAR_BYTES + 1)
    if not data or len(data) > MAX_AVATAR_BYTES:
        return jsonify({"err_msg": "Kích thước ảnh tối đa là 5MB."}), 400

    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    cloud_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
    cloud_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()

    try:
        if cloud_name and cloud_key and cloud_secret:
            import io as _io
            import cloudinary
            from cloudinary import uploader

            cloudinary.config(cloud_name=cloud_name, api_key=cloud_key, api_secret=cloud_secret)
            res = uploader.upload(_io.BytesIO(data))
            file_path = res.get("secure_url")
        else:
            upload_dir = BASE_DIR / "static" / "uploads" / "avatars"
            upload_dir.mkdir(parents=True, exist_ok=True)
            old_avatar = getattr(current_user, "avatar", None) or ""
            filename = f"user_{current_user.maND}_{uuid.uuid4().hex[:10]}{ext}"
            (upload_dir / filename).write_bytes(data)
            file_path = url_for("static", filename=f"uploads/avatars/{filename}")
            if old_avatar.startswith("/static/uploads/avatars/"):
                old_file = upload_dir / Path(old_avatar).name
                if old_file.is_file():
                    try:
                        old_file.unlink()
                    except OSError:
                        pass

        dao.update_user_avatar(current_user.maND, file_path)
        return jsonify({"avatar_url": file_path})
    except Exception:
        db.session.rollback()
        logger.exception("Lỗi khi upload avatar")
        return jsonify({"err_msg": "Upload hình ảnh thất bại!"}), 500


@app.route("/change-password", methods=["GET", "POST"])
@app.route("/change-pass", methods=["GET", "POST"])
@login_required
def change_pass():
    err_msg = None
    success_msg = None
    if request.method == "POST":
        current_password = request.form.get("current_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        if not current_user.check_password(current_password):
            err_msg = "Mật khẩu hiện tại không đúng!"
        elif len(new_password) < 8:
            err_msg = "Mật khẩu mới phải có ít nhất 8 ký tự!"
        elif current_user.check_password(new_password):
            err_msg = "Mật khẩu mới trùng với mật khẩu hiện tại!"
        elif new_password != confirm_password:
            err_msg = "Xác nhận mật khẩu mới không chính xác!"
        else:
            try:
                dao.update_user_password(current_user.maND, new_password)
                success_msg = "Cập nhật mật khẩu thành công!"
            except SQLAlchemyError:
                db.session.rollback()
                err_msg = "Đã có lỗi xảy ra! Vui lòng thực hiện lại sau."
    return render_template(
        "change_pass.html",
        err_msg=err_msg,
        success_msg=success_msg,
        back_url=url_for("user_profile"),
    )


@app.route("/forgot-pass", methods=["GET", "POST"])
@anonymous_user
def forgot_pass():
    if request.args.get("reset") == "1":
        session.pop("forgot_otp", None)
        session.pop("forgot_email", None)
        session.pop("forgot_step", None)
        return redirect(url_for("forgot_pass"))

    err_msg = None
    success_msg = None
    step = session.get("forgot_step", 1)

    if request.method == "POST":
        if step == 1:
            email = (request.form.get("email") or "").strip()[:150]
            user = dao.get_user_by_email(email)
            if user:
                otp = str(random.randint(100000, 999999))
                try:
                    sent = email_service.send_otp_email(user.email, otp)
                    session["forgot_otp"] = otp
                    session["forgot_email"] = user.email
                    session["forgot_step"] = 2
                    success_msg = (
                        "Mã xác thực đã được gửi đến email của bạn."
                        if sent
                        else "Chưa cấu hình SMTP trong .env — mã OTP đã được in ra Terminal để test."
                    )
                except Exception:
                    logger.exception("Lỗi khi gửi email OTP")
                    err_msg = "Không thể gửi email xác thực. Vui lòng kiểm tra cấu hình SMTP!"
            else:
                err_msg = "Email không tồn tại!"
        elif step == 2:
            otp_input = (request.form.get("otp") or "").strip()
            if session.get("forgot_otp") and otp_input == session.get("forgot_otp"):
                session["forgot_step"] = 3
                success_msg = "Xác thực OTP thành công! Vui lòng đặt mật khẩu mới."
            else:
                err_msg = "Nhập sai OTP!"
        elif step == 3:
            new_password = request.form.get("password") or ""
            confirm = request.form.get("confirm_pass") or request.form.get("confirm") or ""
            if len(new_password) < 8:
                err_msg = "Mật khẩu mới phải có ít nhất 8 ký tự!"
            elif new_password != confirm:
                err_msg = "Mật khẩu xác nhận không trùng khớp!"
            else:
                user = dao.get_user_by_email(session.get("forgot_email"))
                if user:
                    try:
                        dao.update_user_password(user.maND, new_password)
                        session.pop("forgot_otp", None)
                        session.pop("forgot_email", None)
                        session.pop("forgot_step", None)
                        flash("Đổi mật khẩu thành công! Vui lòng đăng nhập.", "success")
                        return redirect(url_for("signin"))
                    except SQLAlchemyError:
                        db.session.rollback()
                        err_msg = "Đã có lỗi xảy ra! Vui lòng thực hiện lại sau."
                else:
                    session.pop("forgot_otp", None)
                    session.pop("forgot_email", None)
                    session.pop("forgot_step", None)
                    err_msg = "Người dùng không tồn tại!"

    return render_template(
        "forgot-pass.html",
        step=session.get("forgot_step", 1),
        email=session.get("forgot_email", ""),
        err_msg=err_msg,
        success_msg=success_msg,
    )


@app.route("/pos")
@role_required(VaiTro.NHAN_VIEN, VaiTro.THU_NGAN, VaiTro.ADMIN)
def pos():
    _, ty_le_phi, so_mon_toi_da = dao.get_quy_dinh_values()
    return render_template(
        "pos.html",
        danh_mucs=dao.list_danh_muc(),
        mon_ans=dao.list_active_mon_an(),
        ty_le_phi=ty_le_phi,
        so_mon_toi_da=so_mon_toi_da,
        nhan_viens=dao.list_active_users_by_role(VaiTro.NHAN_VIEN) if current_user.vaiTro == VaiTro.ADMIN else [],
        don_cho_tt=dao.list_pos_orders(trang_thai=TrangThaiHoaDon.CHO_THANH_TOAN, limit=10),
    )


@app.route("/api/pos/orders", methods=["POST"])
@role_required(VaiTro.NHAN_VIEN, VaiTro.ADMIN)
def api_pos_create_order():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(ok=False, error="Dữ liệu gửi lên không hợp lệ."), 400
    try:
        ma_nv_override = payload.get("maNV")
        hd = dao.create_pos_order(
            current_user.maND,
            payload.get("items") or [],
            ma_nv_override=int(ma_nv_override) if ma_nv_override else None,
        )
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        return jsonify(ok=False, error=str(exc)), 400
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Lỗi khi lập đơn POS tại quán")
        return jsonify(ok=False, error="Không thể lập hóa đơn do lỗi hệ thống."), 500
    return jsonify(ok=True, maHD=hd.maHD, tongThanhToan=int(hd.tinh_tong_thanh_toan())), 201


@app.route("/cashier")
@role_required(VaiTro.THU_NGAN, VaiTro.NHAN_VIEN, VaiTro.ADMIN)
def cashier():
    kw = (request.args.get("kw") or "").strip()[:100]
    trang_thai = (request.args.get("trang_thai") or "").strip()
    hoa_dons = dao.list_pos_orders(trang_thai=trang_thai or None, kw=kw or None)
    return render_template(
        "cashier.html",
        hoa_dons=hoa_dons,
        kw=kw,
        trang_thai=trang_thai,
        tao_url_vietqr=dao.tao_url_vietqr,
        thu_ngans=dao.list_active_users_by_role(VaiTro.THU_NGAN) if current_user.vaiTro == VaiTro.ADMIN else [],
    )


@app.route("/cashier/<int:ma_hd>/pay", methods=["POST"])
@role_required(VaiTro.THU_NGAN, VaiTro.ADMIN)
def cashier_pay(ma_hd):
    ma_tn_raw = request.form.get("maThuNgan", type=int)
    phuong_thuc = "VietQR" if request.form.get("phuongThuc") == "qr" else "Tiền mặt"
    try:
        hd = dao.pay_pos_order(ma_hd, current_user.maND, ma_tn_override=ma_tn_raw)
        flash(f"Đã xác nhận thanh toán hóa đơn #{hd.maHD} ({phuong_thuc}) thành công!", "success")
    except LookupError:
        abort(404)
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể xác nhận thanh toán do lỗi hệ thống.", "danger")
    return redirect(url_for("cashier"))


@app.route("/cashier/<int:ma_hd>/cancel", methods=["POST"])
@role_required(VaiTro.THU_NGAN, VaiTro.NHAN_VIEN, VaiTro.ADMIN)
def cashier_cancel(ma_hd):
    try:
        hd = dao.cancel_pos_order(ma_hd, current_user.maND)
        flash(f"Đã hủy hóa đơn #{hd.maHD}.", "info")
    except LookupError:
        abort(404)
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể hủy hóa đơn do lỗi hệ thống.", "danger")
    return redirect(url_for("cashier"))


@app.route("/signin", methods=["GET", "POST"])
@anonymous_user
def signin():
    raw_next = request.values.get("next", "")
    next_url = raw_next if is_safe_next_url(raw_next) else ""
    if request.method == "POST":
        ten_dang_nhap = (request.form.get("tenDangNhap") or "").strip()[:100]
        user = dao.authenticate_user(ten_dang_nhap, request.form.get("matKhau") or "")
        if user is None:
            return render_template("signin.html", error=GENERIC_LOGIN_ERROR, ten_dang_nhap=ten_dang_nhap, next_url=next_url), 401
        session.clear()
        login_user(user)
        flash(f"Xin chào, {user.tenDangNhap}!", "success")
        return redirect(next_url or get_default_redirect_for_user(user))
    return render_template("signin.html", error=None, ten_dang_nhap="", next_url=next_url)


@app.route("/signup", methods=["GET", "POST"])
@anonymous_user
def signup():
    values = {"tenDangNhap": "", "email": "", "soDienThoai": ""}
    if request.method == "POST":
        values = {
            "tenDangNhap": (request.form.get("tenDangNhap") or "").strip()[:100],
            "email": (request.form.get("email") or "").strip()[:150],
            "soDienThoai": (request.form.get("soDienThoai") or "").strip()[:20],
        }
        try:
            dao.register_customer(
                values["tenDangNhap"],
                request.form.get("matKhau") or "",
                request.form.get("xacNhanMatKhau") or "",
                email=values["email"],
                so_dien_thoai=values["soDienThoai"],
            )
        except ValueError as exc:
            db.session.rollback()
            return render_template("signup.html", error=str(exc), values=values), 400
        except SQLAlchemyError:
            db.session.rollback()
            return render_template("signup.html", error="Không thể đăng ký do lỗi hệ thống, vui lòng thử lại.", values=values), 500
        flash("Đăng ký thành công! Vui lòng đăng nhập.", "success")
        return redirect(url_for("signin"))
    return render_template("signup.html", error=None, values=values)


@app.route("/signout", methods=["POST"])
def signout():
    logout_user()
    session.clear()
    flash("Bạn đã đăng xuất.", "info")
    return redirect(url_for("index"))


@app.route("/menu")
def menu():
    q = (request.args.get("q") or "").strip()[:100]
    ma_dm = request.args.get("dm", type=int)
    return render_template(
        "menu.html",
        danh_mucs=dao.list_danh_muc(),
        mon_ans=dao.list_active_mon_an(ma_dm=ma_dm, q=q),
        q=q,
        ma_dm=ma_dm,
    )


@app.route("/cart")
@role_required(VaiTro.KHACH_HANG)
def cart():
    cleaned, removed, summary = dao.inspect_and_clean_cart(_get_cart())
    for msg in removed:
        flash(msg, "warning")
    _save_cart(cleaned)
    return render_template("cart.html", summary=summary)


@app.route("/cart/add", methods=["POST"])
@role_required(VaiTro.KHACH_HANG)
def cart_add():
    ma_mon = request.form.get("maMon", type=int)
    so_luong = request.form.get("soLuong", default=1, type=int)
    if ma_mon is None:
        flash("Món ăn không hợp lệ.", "danger")
        return _redirect_back()
    try:
        cleaned, removed, mon = dao.add_item_to_cart(_get_cart(), ma_mon, 1 if so_luong is None else so_luong)
    except ValueError as exc:
        flash(str(exc), "danger")
        return _redirect_back()
    for msg in removed:
        flash(msg, "warning")
    _save_cart(cleaned)
    flash(f"Đã thêm '{mon.tenMon}' vào giỏ hàng.", "success")
    return _redirect_back()


@app.route("/cart/update", methods=["POST"])
@role_required(VaiTro.KHACH_HANG)
def cart_update():
    ma_mon = request.form.get("maMon", type=int)
    action = request.form.get("action")
    so_luong = request.form.get("soLuong", type=int)
    if ma_mon is None or (action not in ("inc", "dec") and so_luong is None):
        flash("Yêu cầu cập nhật giỏ hàng không hợp lệ.", "danger")
        return redirect(url_for("cart"))
    try:
        cleaned, removed = dao.update_cart_item_quantity(
            _get_cart(),
            ma_mon,
            action=action if action in ("inc", "dec") else None,
            so_luong_moi=so_luong,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("cart"))
    for msg in removed:
        flash(msg, "warning")
    _save_cart(cleaned)
    return redirect(url_for("cart"))


@app.route("/cart/remove", methods=["POST"])
@role_required(VaiTro.KHACH_HANG)
def cart_remove():
    ma_mon = request.form.get("maMon", type=int)
    if ma_mon is None:
        flash("Món ăn không hợp lệ.", "danger")
        return redirect(url_for("cart"))
    cleaned, removed = dao.remove_cart_item(_get_cart(), ma_mon)
    for msg in removed:
        flash(msg, "warning")
    _save_cart(cleaned)
    flash("Đã xóa món khỏi giỏ hàng.", "info")
    return redirect(url_for("cart"))


@app.route("/cart/clear", methods=["POST"])
@role_required(VaiTro.KHACH_HANG)
def cart_clear():
    _save_cart({})
    flash("Đã xóa hết giỏ hàng.", "info")
    return redirect(url_for("cart"))


@app.route("/cart/checkout", methods=["POST"])
@role_required(VaiTro.KHACH_HANG)
def cart_checkout():
    current_cart = _get_cart()
    if not current_cart:
        flash("Giỏ hàng của bạn đang trống.", "warning")
        return redirect(url_for("cart"))
    try:
        hoa_don = dao.checkout_online_cart(current_user.maND, current_cart)
    except dao.HiddenCartItemsError as exc:
        _save_cart(exc.cleaned_cart)
        for msg in exc.removed_messages:
            flash(msg, "warning")
        flash(str(exc), "danger")
        return redirect(url_for("cart"))
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("cart"))
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Lỗi khi thanh toán giỏ hàng")
        flash("Thanh toán không thành công do lỗi hệ thống. Giỏ hàng của bạn vẫn được giữ nguyên.", "danger")
        return redirect(url_for("cart"))
    _save_cart({})
    flash("Đặt món thành công! Cảm ơn bạn đã ủng hộ CAFE SHQ.", "success")
    return redirect(url_for("order_detail", ma_hd=hoa_don.maHD))


@app.route("/orders")
@role_required(VaiTro.KHACH_HANG)
def orders():
    return render_template("customer.html", orders=dao.list_customer_orders(current_user.maND), order=None)


@app.route("/orders/<int:ma_hd>")
@role_required(VaiTro.KHACH_HANG)
def order_detail(ma_hd):
    order = dao.get_customer_order_detail(ma_hd, current_user.maND)
    if order is None:
        abort(404)
    return render_template("customer.html", orders=None, order=order)


@app.cli.command("init-db")
@click.option("--drop", is_flag=True, help="Xóa database cũ (nếu có) rồi tạo lại.")
@click.option("--yes", is_flag=True, help="Không hỏi xác nhận khi dùng --drop.")
def init_db_command(drop, yes):
    db_name = get_configured_db_name()
    try:
        dao.validate_db_name(db_name)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if drop and not yes:
        click.confirm(f"Thao tác sẽ XÓA TOÀN BỘ database '{db_name}'. Tiếp tục?", abort=True)
    try:
        count = dao.init_database(db_name=db_name, drop=drop)
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        raise click.ClickException(str(exc))
    except DBAPIError as exc:
        raise click.ClickException(f"Lỗi MySQL: {exc.orig}")
    click.echo(f"Đã khởi tạo database '{db_name}' ({count} câu lệnh SQL).")


@app.cli.command("seed")
def seed_command():
    try:
        summary = dao.seed_database()
    except DBAPIError as exc:
        raise click.ClickException(f"Lỗi MySQL: {exc.orig}")
    except (ValueError, KeyError) as exc:
        raise click.ClickException(f"Dữ liệu seed không hợp lệ: {exc}")
    click.echo(f"Seed hoàn tất ({', '.join(f'{k}: +{v}' for k, v in summary.items())}).")


if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_RUN_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_RUN_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "1") == "1",
    )
