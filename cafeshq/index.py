"""Điểm vào duy nhất của ứng dụng CAFE SHQ: route, user_loader, context processor, error handler, CLI.

Chạy: `python -m cafeshq.index` (từ thư mục gốc repo).
CLI:  `flask --app cafeshq.index init-db [--drop] [--yes]` và `flask --app cafeshq.index seed`.
"""

from __future__ import annotations

import logging
import os
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import urlsplit

import click
from flask import abort, flash, redirect, render_template, render_template_string, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from cafeshq import app, csrf, db, get_configured_db_name, login
from cafeshq import admin as _admin_registration
from cafeshq import dao
from cafeshq.decorators import anonymous_user, get_default_redirect_for_user, is_safe_next_url, role_required
from cafeshq.models import VaiTro

logger = logging.getLogger(__name__)

CART_SESSION_KEY = "cart"
GENERIC_LOGIN_ERROR = "Tên đăng nhập hoặc mật khẩu không đúng."


@login.user_loader
def load_user(user_id):
    return dao.get_active_user_by_id(user_id)


@app.template_filter("vnd")
def format_vnd(value) -> str:
    """25000 -> '25,000đ'."""
    try:
        amount = Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return "0đ"
    return f"{int(amount):,}đ"


@app.template_filter("qty")
def format_qty(value) -> str:
    """Số lượng ngắn gọn, tối đa 3 số lẻ: 24.000 -> '24.0', 26.500 -> '26.5', 2.125 -> '2.125'."""
    try:
        dec = Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return "0.0"
    text = format(dec.normalize(), "f")
    if "." not in text:
        text += ".0"
    return text


@app.template_filter("qty_input")
def format_qty_input(value) -> str:
    """Giá trị điền sẵn cho ô input số (không có .0 thừa)."""
    try:
        dec = Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return "0"
    return format(dec.normalize(), "f")


@app.template_filter("pct")
def format_pct(value) -> str:
    """5.00 -> '5', 7.50 -> '7.5'."""
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return "0"
    return format(dec.normalize(), "f")


def _get_cart() -> dict:
    cart = session.get(CART_SESSION_KEY)
    return cart if isinstance(cart, dict) else {}


def _save_cart(cart: dict) -> None:
    if cart:
        session[CART_SESSION_KEY] = {str(k): int(v) for k, v in cart.items()}
    else:
        session.pop(CART_SESSION_KEY, None)
    session.modified = True


@app.context_processor
def inject_globals():
    cart_count = 0
    if current_user.is_authenticated and current_user.vaiTro == VaiTro.KHACH_HANG:
        for qty in _get_cart().values():
            try:
                cart_count += max(int(qty), 0)
            except (TypeError, ValueError):
                continue
    return {"cart_count": cart_count, "VaiTro": VaiTro}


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


def _render_error(code: int, title: str, message: str):
    return render_template_string(ERROR_TEMPLATE, code=code, title=title, message=message), code


@app.errorhandler(400)
def handle_400(_err):
    return _render_error(400, "Yêu cầu không hợp lệ", "Yêu cầu không hợp lệ hoặc phiên làm việc đã hết hạn. Vui lòng tải lại trang và thử lại.")


@app.errorhandler(CSRFError)
def handle_csrf(_err):
    return _render_error(400, "Phiên làm việc đã hết hạn", "Mã bảo mật biểu mẫu (CSRF) không hợp lệ hoặc đã hết hạn. Vui lòng tải lại trang và thử lại.")


@app.errorhandler(403)
def handle_403(_err):
    return _render_error(403, "Không có quyền truy cập", "Tài khoản của bạn không có quyền truy cập chức năng này.")


@app.errorhandler(404)
def handle_404(_err):
    return _render_error(404, "Không tìm thấy trang", "Trang hoặc dữ liệu bạn yêu cầu không tồn tại.")


@app.errorhandler(405)
def handle_405(_err):
    return _render_error(405, "Phương thức không được hỗ trợ", "Thao tác này không được phép bằng phương thức hiện tại.")


@app.errorhandler(500)
def handle_500(_err):
    db.session.rollback()
    return _render_error(500, "Lỗi hệ thống", "Đã xảy ra lỗi không mong muốn. Vui lòng thử lại sau.")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact")
def contact():
    return render_template("contact.html")


@app.route("/change-pass")
@login_required
def change_pass():
    return render_template("change_pass.html")


@app.route("/forgot-pass")
@anonymous_user
def forgot_pass():
    return render_template("forgot-pass.html")


@app.route("/pos")
@role_required(VaiTro.NHAN_VIEN, VaiTro.THU_NGAN, VaiTro.ADMIN)
def pos():
    return render_template("pos.html")


@app.route("/signin", methods=["GET", "POST"])
@anonymous_user
def signin():
    raw_next = request.values.get("next", "")
    next_url = raw_next if is_safe_next_url(raw_next) else ""

    if request.method == "POST":
        ten_dang_nhap = (request.form.get("tenDangNhap") or "").strip()[:100]
        mat_khau = request.form.get("matKhau") or ""
        user = dao.authenticate_user(ten_dang_nhap, mat_khau)
        if user is None:
            return (
                render_template("signin.html", error=GENERIC_LOGIN_ERROR, ten_dang_nhap=ten_dang_nhap, next_url=next_url),
                401,
            )
        session.clear()
        login_user(user)
        flash(f"Xin chào, {user.tenDangNhap}!", "success")
        if next_url:
            return redirect(next_url)
        return redirect(get_default_redirect_for_user(user))

    return render_template("signin.html", error=None, ten_dang_nhap="", next_url=next_url)


@app.route("/signup", methods=["GET", "POST"])
@anonymous_user
def signup():
    form_values = {"tenDangNhap": "", "email": "", "soDienThoai": ""}
    if request.method == "POST":
        form_values = {
            "tenDangNhap": (request.form.get("tenDangNhap") or "").strip()[:100],
            "email": (request.form.get("email") or "").strip()[:150],
            "soDienThoai": (request.form.get("soDienThoai") or "").strip()[:20],
        }
        try:
            dao.register_customer(
                form_values["tenDangNhap"],
                request.form.get("matKhau") or "",
                request.form.get("xacNhanMatKhau") or "",
                email=form_values["email"],
                so_dien_thoai=form_values["soDienThoai"],
            )
        except ValueError as exc:
            db.session.rollback()
            return render_template("signup.html", error=str(exc), values=form_values), 400
        except SQLAlchemyError:
            db.session.rollback()
            return render_template("signup.html", error="Không thể đăng ký do lỗi hệ thống, vui lòng thử lại.", values=form_values), 500
        flash("Đăng ký thành công! Vui lòng đăng nhập.", "success")
        return redirect(url_for("signin"))
    return render_template("signup.html", error=None, values=form_values)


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
    danh_mucs = dao.list_danh_muc()
    mon_ans = dao.list_active_mon_an(ma_dm=ma_dm, q=q)
    return render_template("menu.html", danh_mucs=danh_mucs, mon_ans=mon_ans, q=q, ma_dm=ma_dm)


def _redirect_back(default_endpoint: str = "menu"):
    """Quay lại trang trước (chỉ đường dẫn nội bộ an toàn)."""
    target = request.form.get("next", "")
    if is_safe_next_url(target):
        return redirect(target)
    ref = request.referrer
    if ref:
        parts = urlsplit(ref)
        if parts.netloc == request.host:
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            if is_safe_next_url(path):
                return redirect(path)
    return redirect(url_for(default_endpoint))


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
        cleaned, removed, mon = dao.add_item_to_cart(_get_cart(), ma_mon, so_luong if so_luong is not None else 1)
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
def order_detail(ma_hd: int):
    order = dao.get_customer_order_detail(ma_hd, current_user.maND)
    if order is None:
        abort(404)
    return render_template("customer.html", orders=None, order=order)


@app.cli.command("init-db")
@click.option("--drop", is_flag=True, help="Xóa database cũ (nếu có) rồi tạo lại.")
@click.option("--yes", is_flag=True, help="Không hỏi xác nhận khi dùng --drop.")
def init_db_command(drop: bool, yes: bool):
    """Tạo database utf8mb4 và chạy data/schema.sql."""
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
    """Nạp dữ liệu mẫu từ data/seed.json (chạy lại nhiều lần vẫn an toàn)."""
    try:
        summary = dao.seed_database()
    except DBAPIError as exc:
        raise click.ClickException(f"Lỗi MySQL: {exc.orig}")
    except (ValueError, KeyError) as exc:
        raise click.ClickException(f"Dữ liệu seed không hợp lệ: {exc}")
    parts = ", ".join(f"{k}: +{v}" for k, v in summary.items())
    click.echo(f"Seed hoàn tất ({parts}).")


if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_RUN_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_RUN_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )
