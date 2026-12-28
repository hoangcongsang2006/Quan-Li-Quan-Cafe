"""Đăng ký Flask-Admin: trang quản trị chỉ cho ADMIN và các màn hình quản lý kho (KhoView).

Ghi chú CSRF:
- Toàn bộ blueprint do Flask-Admin tạo ra được exempt khỏi CSRFProtect toàn cục.
- Mọi request POST của KhoView tự gọi `flask_wtf.csrf.validate_csrf`.
- Các ModelView thêm sau này PHẢI khai báo `form_base_class = SecureForm` (xem SecureModelViewMixin).
"""

from __future__ import annotations

import re
from typing import Any

from flask import abort, flash, jsonify, redirect, request, url_for
from flask_admin import Admin as FlaskAdmin
from flask_admin import AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from flask_admin.form import SecureForm
from flask_admin.menu import MenuLink
from flask_login import current_user
from flask_wtf.csrf import validate_csrf
from sqlalchemy.exc import SQLAlchemyError
from wtforms.validators import ValidationError

from cafeshq import app, csrf, db, login
from cafeshq import dao
from cafeshq.decorators import is_safe_next_url
from cafeshq.models import NguoiDung, NguyenLieu, VaiTro

LINE_FIELD_PATTERN = re.compile(r"^lines-(\d{1,4})-(maNL|soLuong|donGiaNhap)$")
MAX_LINES_PER_PHIEU = 200


def _is_admin() -> bool:
    return bool(current_user.is_authenticated and current_user.vaiTro == VaiTro.ADMIN)


def _csrf_ok() -> bool:
    """Kiểm tra CSRF token cho POST của Flask-Admin (bỏ qua khi tắt CSRF trong môi trường test)."""
    if not app.config.get("WTF_CSRF_ENABLED", True):
        return True
    token = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRFToken")
        or request.headers.get("X-CSRF-Token")
    )
    try:
        validate_csrf(token)
    except ValidationError:
        return False
    return True


class AdminOnlyMixin:
    """Chỉ ADMIN được truy cập; chưa đăng nhập -> signin kèm next; sai vai trò -> 403."""

    def is_accessible(self) -> bool:
        return _is_admin()

    def inaccessible_callback(self, name, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("signin", next=request.path))
        abort(403)


class SecureModelViewMixin:
    """Dùng cho các ModelView sau này: `class XView(SecureModelViewMixin, AdminOnlyMixin, ModelView)`."""

    form_base_class = SecureForm


class SecureAdminIndexView(AdminOnlyMixin, AdminIndexView):
    """Trang /admin/ chỉ dành cho ADMIN; chuyển thẳng tới màn hình kho."""

    @expose("/")
    def index(self):
        return redirect(url_for("kho.index"))


class KhoView(AdminOnlyMixin, BaseView):
    """Các màn hình Danh sách tồn kho và Phiếu nhập kho."""

    @expose("/")
    def index(self):
        q = (request.args.get("q") or "").strip()[:100]
        items = dao.list_nguyen_lieu(q)
        so_sap_het = dao.count_nguyen_lieu_sap_het()
        return self.render(
            "admin/kho.html",
            items=items,
            q=q,
            so_sap_het=so_sap_het,
            active_tab="kho",
        )

    def _redirect_kho(self):
        q = (request.form.get("q") or "").strip()[:100]
        if q:
            return redirect(url_for("kho.index", q=q))
        return redirect(url_for("kho.index"))

    @expose("/<int:ma_nl>/sua", methods=("POST",))
    def sua_nguyen_lieu(self, ma_nl: int):
        if not _csrf_ok():
            abort(400)
        try:
            nl = dao.update_nguyen_lieu(
                ma_nl,
                request.form.get("tenNL"),
                request.form.get("donVi"),
                request.form.get("soLuongTon"),
                request.form.get("mucTonToiThieu"),
            )
        except LookupError:
            abort(404)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return self._redirect_kho()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Không thể cập nhật nguyên liệu do lỗi hệ thống, vui lòng thử lại.", "danger")
            return self._redirect_kho()
        flash(f"Đã cập nhật nguyên liệu '{nl.tenNL}'.", "success")
        return self._redirect_kho()

    @expose("/<int:ma_nl>/xoa", methods=("POST",))
    def xoa_nguyen_lieu(self, ma_nl: int):
        if not _csrf_ok():
            abort(400)
        try:
            dao.delete_nguyen_lieu(ma_nl)
        except LookupError:
            abort(404)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return self._redirect_kho()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Không thể xóa nguyên liệu do lỗi hệ thống, vui lòng thử lại.", "danger")
            return self._redirect_kho()
        flash("Đã xóa nguyên liệu.", "success")
        return self._redirect_kho()

    @expose("/nguyen-lieu/tao", methods=("POST",))
    def tao_nguyen_lieu(self):
        """API JSON tạo nhanh mặt hàng mới từ màn Tạo phiếu nhập (fetch + X-CSRFToken)."""
        if not _csrf_ok():
            return jsonify(ok=False, error="Phiên làm việc đã hết hạn (CSRF). Vui lòng tải lại trang."), 400
        payload: Any = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(ok=False, error="Dữ liệu gửi lên không hợp lệ."), 400
        try:
            nl = dao.create_nguyen_lieu(
                payload.get("tenNL"),
                payload.get("donVi"),
                payload.get("mucTonToiThieu", "5"),
            )
        except ValueError as exc:
            db.session.rollback()
            return jsonify(ok=False, error=str(exc)), 400
        except SQLAlchemyError:
            db.session.rollback()
            return jsonify(ok=False, error="Không thể tạo mặt hàng do lỗi hệ thống."), 500
        return jsonify(
            ok=True,
            item={"maNL": nl.maNL, "tenNL": nl.tenNL, "donVi": nl.donVi},
        ), 201

    @staticmethod
    def _parse_lines(form) -> list[dict[str, Any]]:
        buckets: dict[int, dict[str, Any]] = {}
        for key in form.keys():
            match = LINE_FIELD_PATTERN.match(key)
            if match:
                buckets.setdefault(int(match.group(1)), {})[match.group(2)] = form.get(key)
        return [buckets[i] for i in sorted(buckets)]

    @staticmethod
    def _build_prefill(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Giữ lại dữ liệu người dùng đã nhập để hiển thị lại form khi lỗi."""
        ids: list[int] = []
        for line in lines:
            try:
                ids.append(int(str(line.get("maNL", "")).strip()))
            except ValueError:
                continue
        nl_map = {}
        if ids:
            nl_map = {
                nl.maNL: nl
                for nl in db.session.query(NguyenLieu).filter(NguyenLieu.maNL.in_(ids)).all()
            }
        prefill = []
        for line in lines:
            try:
                ma = int(str(line.get("maNL", "")).strip())
            except ValueError:
                continue
            nl = nl_map.get(ma)
            if nl is None:
                continue
            prefill.append(
                {
                    "maNL": nl.maNL,
                    "tenNL": nl.tenNL,
                    "donVi": nl.donVi,
                    "soLuong": str(line.get("soLuong") or "")[:20],
                    "donGiaNhap": str(line.get("donGiaNhap") or "")[:20],
                }
            )
        return prefill

    def _render_tao_phieu(self, ngay_nhap: str, prefill: list[dict[str, Any]], status: int = 200):
        from datetime import date, timedelta

        today = date.today()
        return (
            self.render(
                "admin/phieu-nhap.html",
                items=dao.list_nguyen_lieu(),
                ngay_nhap=ngay_nhap or today.isoformat(),
                max_ngay=(today + timedelta(days=1)).isoformat(),
                prefill=prefill,
                active_tab="phieu",
            ),
            status,
        )

    @expose("/phieu-nhap/tao", methods=("GET", "POST"))
    def tao_phieu_nhap(self):
        if request.method == "GET":
            return self._render_tao_phieu("", [])

        if not _csrf_ok():
            abort(400)

        ngay_nhap = (request.form.get("ngayNhap") or "").strip()[:10]
        lines = self._parse_lines(request.form)

        if len(lines) > MAX_LINES_PER_PHIEU:
            flash(f"Mỗi phiếu nhập tối đa {MAX_LINES_PER_PHIEU} dòng.", "danger")
            return self._render_tao_phieu(ngay_nhap, [], 400)

        try:
            phieu = dao.create_phieu_nhap_kho(current_user.maND, ngay_nhap, lines)
        except (ValueError, PermissionError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return self._render_tao_phieu(ngay_nhap, self._build_prefill(lines), 400)
        except SQLAlchemyError:
            db.session.rollback()
            flash("Không thể lưu phiếu nhập do lỗi hệ thống. Dữ liệu chưa được ghi nhận.", "danger")
            return self._render_tao_phieu(ngay_nhap, self._build_prefill(lines), 500)

        flash(f"Nhập kho thành công! Đã tạo phiếu nhập #{phieu.maPhieu}.", "success")
        return redirect(url_for("kho.xem_phieu_nhap", ma_phieu=phieu.maPhieu))

    @expose("/phieu-nhap/<int:ma_phieu>")
    def xem_phieu_nhap(self, ma_phieu: int):
        phieu = dao.get_phieu_nhap_kho(ma_phieu)
        if phieu is None:
            abort(404)
        return self.render("admin/phieu-nhap-xem.html", phieu=phieu, active_tab="phieu")


class AccountAdminView(SecureModelViewMixin, AdminOnlyMixin, ModelView):
    """Quản lý tài khoản nhiều vai trò (ADMIN, NHAN_VIEN, THU_NGAN, KHACH_HANG) giống AccountAdminView."""

    can_create = True
    can_edit = True
    can_delete = True

    column_list = (
        "maND",
        "tenDangNhap",
        "matKhau",
        "email",
        "soDienThoai",
        "vaiTro",
        "active",
        "created_at",
    )
    form_columns = (
        "tenDangNhap",
        "matKhau",
        "email",
        "soDienThoai",
        "vaiTro",
        "active",
    )
    column_searchable_list = ("tenDangNhap", "email", "soDienThoai")
    column_filters = ("vaiTro", "active")
    column_default_sort = ("maND", False)
    column_labels = {
        "maND": "Mã ND",
        "tenDangNhap": "Tên đăng nhập",
        "matKhau": "Mật khẩu",
        "email": "Email",
        "soDienThoai": "Số điện thoại",
        "vaiTro": "Vai trò",
        "active": "Trạng thái (Active)",
        "created_at": "Ngày tạo",
    }

    def create_model(self, form):
        """Khởi tạo đúng lớp con polymorphic (Admin, NhanVien, ThuNgan, KhachHang) theo vaiTro đã chọn."""
        try:
            role_cls = dao.ROLE_CLASS_MAP.get(form.vaiTro.data, NguoiDung)
            model = role_cls()
            form.populate_obj(model)
            self.session.add(model)
            self._on_model_change(form, model, True)
            self.session.commit()
        except Exception as ex:
            if not self.handle_view_exception(ex):
                flash(f"Không thể tạo tài khoản: {ex}", "error")
            self.session.rollback()
            return False
        else:
            self.after_model_change(form, model, True)
        return model

    def on_model_change(self, form, model, is_created):
        """Tự động chuẩn hóa dữ liệu và băm mật khẩu pbkdf2:sha256 khi tạo mới hoặc đổi mật khẩu."""
        model.tenDangNhap = (model.tenDangNhap or "").strip()
        if not model.tenDangNhap:
            raise ValidationError("Tên đăng nhập không được để trống.")

        model.email = (model.email or "").strip() or None
        model.soDienThoai = (model.soDienThoai or "").strip() or None

        raw_pw = (form.matKhau.data or "").strip()
        if not raw_pw:
            raise ValidationError("Mật khẩu không được để trống.")
        if not raw_pw.startswith("pbkdf2:sha256:"):
            model.set_password(raw_pw)
        else:
            model.matKhau = raw_pw


admin_site = FlaskAdmin(
    app,
    name="CAFE SHQ",
    index_view=SecureAdminIndexView(name="Trang quản trị", url="/admin"),
    template_mode="bootstrap4",
)
kho_view = KhoView(name="Kho", endpoint="kho", url="/admin/kho")
account_view = AccountAdminView(
    NguoiDung,
    db.session,
    name="Tài khoản",
    endpoint="nguoidung",
    url="/admin/nguoidung",
)
admin_site.add_view(kho_view)
admin_site.add_view(account_view)
admin_site.add_link(MenuLink(name="Về trang chủ Web", url="/"))

for _view in admin_site._views:
    if getattr(_view, "blueprint", None) is not None:
        csrf.exempt(_view.blueprint)

for _rule in app.url_map.iter_rules():
    if _rule.endpoint.startswith(("admin.", "kho.", "nguoidung.")):
        _rule.strict_slashes = False
app.url_map.update()

__all__ = [
    "admin_site",
    "kho_view",
    "account_view",
    "AccountAdminView",
    "is_safe_next_url",
    "SecureModelViewMixin",
    "AdminOnlyMixin",
]
