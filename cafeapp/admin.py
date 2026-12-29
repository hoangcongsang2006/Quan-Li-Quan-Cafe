"""Đăng ký Flask-Admin: trang quản trị cho ADMIN (Kho, Thực đơn, Danh mục, Quy định, Tài khoản, Thống kê)."""

from __future__ import annotations

import io
from decimal import Decimal
from pathlib import Path
from typing import Any

from flask import abort, flash, jsonify, redirect, request, send_file, url_for
from flask_admin import Admin as FlaskAdmin
from flask_admin import AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from flask_admin.form import SecureForm
from flask_admin.menu import MenuLink
from flask_login import current_user
from markupsafe import Markup, escape
from sqlalchemy.exc import SQLAlchemyError
from wtforms.validators import ValidationError

from cafeapp import app, dao, db
from cafeapp.decorators import is_safe_next_url
from cafeapp.models import (
    ANH_MAC_DINH,
    DanhMuc,
    HoaDon,
    MonAn,
    NguoiDung,
    NguyenLieu,
    PhieuNhapKho,
    QuyDinh,
    VaiTro,
)

MAX_LINES_PER_PHIEU = 200


def _is_admin() -> bool:
    return bool(current_user.is_authenticated and current_user.vaiTro == VaiTro.ADMIN)


def _register_vn_pdf_fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if "CafeVN" in pdfmetrics.getRegisteredFontNames():
        return "CafeVN", "CafeVN-Bold"

    candidates = [
        (Path("C:/Windows/Fonts/times.ttf"), Path("C:/Windows/Fonts/timesbd.ttf")),
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    ]
    for reg_path, bold_path in candidates:
        if reg_path.is_file() and bold_path.is_file():
            pdfmetrics.registerFont(TTFont("CafeVN", str(reg_path)))
            pdfmetrics.registerFont(TTFont("CafeVN-Bold", str(bold_path)))
            return "CafeVN", "CafeVN-Bold"
    return "Helvetica", "Helvetica-Bold"


def _build_phieu_nhap_pdf(ngay_vn: str, nguoi_lap: str, rows: list[tuple[int, str, str, str]]) -> io.BytesIO:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    font_reg, font_bold = _register_vn_pdf_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="Phiếu Nhập Kho - CAFE SHQ",
    )

    brown = colors.HexColor("#7B3A10")
    dark = colors.HexColor("#4A2511")
    cream = colors.HexColor("#FDEBD3")
    border_col = colors.HexColor("#B8A38E")

    st_brand = ParagraphStyle("Brand", fontName=font_bold, fontSize=15, leading=19, textColor=brown)
    st_title = ParagraphStyle("Title", fontName=font_bold, fontSize=16, leading=21, textColor=dark)
    st_meta = ParagraphStyle("Meta", fontName=font_reg, fontSize=10.5, leading=15, alignment=TA_RIGHT, textColor=colors.black)
    st_th_c = ParagraphStyle("THC", fontName=font_bold, fontSize=10.5, leading=14, alignment=TA_CENTER, textColor=dark)
    st_th_l = ParagraphStyle("THL", fontName=font_bold, fontSize=10.5, leading=14, alignment=TA_LEFT, textColor=dark)
    st_th_r = ParagraphStyle("THR", fontName=font_bold, fontSize=10.5, leading=14, alignment=TA_RIGHT, textColor=dark)
    st_td_c = ParagraphStyle("TDC", fontName=font_reg, fontSize=10.5, leading=14, alignment=TA_CENTER)
    st_td_l = ParagraphStyle("TDL", fontName=font_bold, fontSize=10.5, leading=14, alignment=TA_LEFT)
    st_td_u = ParagraphStyle("TDU", fontName=font_reg, fontSize=10.5, leading=14, alignment=TA_LEFT)
    st_td_r = ParagraphStyle("TDR", fontName=font_bold, fontSize=10.5, leading=14, alignment=TA_RIGHT)
    st_sig = ParagraphStyle("Sig", fontName=font_bold, fontSize=11, leading=15, alignment=TA_CENTER)
    st_sig_sub = ParagraphStyle("SigSub", fontName=font_reg, fontSize=9.5, leading=13, alignment=TA_CENTER, textColor=colors.HexColor("#555555"))

    header_tbl = Table(
        [[
            [Paragraph("CAFE SHQ", st_brand), Paragraph("PHIẾU NHẬP KHO", st_title)],
            Paragraph(f"<b>Ngày nhập:</b> {escape(ngay_vn)}<br/><b>Người lập:</b> {escape(nguoi_lap)}", st_meta),
        ]],
        colWidths=[104 * mm, 70 * mm],
    )
    header_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))

    table_data = [[
        Paragraph("STT", st_th_c),
        Paragraph("Tên nguyên liệu", st_th_l),
        Paragraph("Đơn vị", st_th_l),
        Paragraph("Số lượng", st_th_r),
    ]]
    for stt, ten_nl, don_vi, sl_text in rows:
        table_data.append([
            Paragraph(str(stt), st_td_c),
            Paragraph(escape(ten_nl), st_td_l),
            Paragraph(escape(don_vi), st_td_u),
            Paragraph(escape(sl_text), st_td_r),
        ])

    items_tbl = Table(table_data, colWidths=[16 * mm, 92 * mm, 34 * mm, 32 * mm], repeatRows=1)
    items_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), cream),
        ("GRID", (0, 0), (-1, -1), 0.6, border_col),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ]))

    sig_tbl = Table(
        [[
            [Paragraph("Người giao hàng", st_sig), Paragraph("(Ký, ghi rõ họ tên)", st_sig_sub)],
            [Paragraph("Người lập phiếu", st_sig), Paragraph(escape(nguoi_lap), st_sig_sub)],
        ]],
        colWidths=[87 * mm, 87 * mm],
    )
    sig_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))

    story = [
        header_tbl,
        Spacer(1, 3 * mm),
        HRFlowable(width="100%", thickness=1.4, color=dark, spaceAfter=6 * mm),
        items_tbl,
        Spacer(1, 14 * mm),
        sig_tbl,
    ]
    doc.build(story)
    buf.seek(0)
    return buf


class AdminOnlyMixin:
    """Chỉ ADMIN được truy cập; chưa đăng nhập -> signin kèm next; sai vai trò -> 403."""

    def is_accessible(self) -> bool:
        return _is_admin()

    def inaccessible_callback(self, name, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("signin", next=request.path))
        abort(403)


class SecureModelViewMixin:
    """Dùng cho các ModelView có bật CSRF bảo vệ biểu mẫu."""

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
        phieu_nhaps = dao.list_phieu_nhap_kho(limit=10)
        return self.render(
            "admin/kho.html",
            items=items,
            q=q,
            so_sap_het=so_sap_het,
            phieu_nhaps=phieu_nhaps,
            active_tab="kho",
        )

    def _redirect_kho(self):
        q = (request.form.get("q") or "").strip()[:100]
        if q:
            return redirect(url_for("kho.index", q=q))
        return redirect(url_for("kho.index"))

    @expose("/<int:ma_nl>/sua", methods=("POST",))
    def sua_nguyen_lieu(self, ma_nl: int):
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
        """API JSON tạo nhanh mặt hàng mới từ màn Tạo phiếu nhập."""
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
    def _parse_lines(form):
        buckets = {}
        allowed = {"maNL", "soLuong", "donGiaNhap"}
        for key in form.keys():
            parts = key.split("-", 2)
            if len(parts) == 3 and parts[0] == "lines" and parts[1].isdigit() and parts[2] in allowed:
                buckets.setdefault(int(parts[1]), {})[parts[2]] = form.get(key)
        return [buckets[i] for i in sorted(buckets)]

    @staticmethod
    def _build_prefill(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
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

    @expose("/phieu-nhap/xuat-pdf", methods=("POST",))
    def xuat_phieu_nhap_pdf(self):
        from datetime import date

        ngay_raw = (request.form.get("ngayNhap") or "").strip()[:10]
        lines = self._parse_lines(request.form)
        if not lines or len(lines) > MAX_LINES_PER_PHIEU:
            flash("Vui lòng chọn ít nhất 1 mặt hàng hợp lệ để xuất PDF.", "danger")
            return redirect(url_for("kho.tao_phieu_nhap"))

        try:
            ngay_dt = dao._parse_ngay_nhap(ngay_raw)
        except ValueError:
            ngay_dt = date.today()

        parsed_items = []
        seen_ids = set()
        for idx, line in enumerate(lines, start=1):
            try:
                ma_nl = int(str(line.get("maNL", "")).strip())
                if ma_nl in seen_ids:
                    continue
                seen_ids.add(ma_nl)
                sl = dao.parse_decimal_value(line.get("soLuong"), f"Số lượng (dòng {idx})", max_decimals=3, allow_zero=False)
                parsed_items.append((ma_nl, sl))
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("kho.tao_phieu_nhap"))

        nl_map = {
            nl.maNL: nl
            for nl in db.session.query(NguyenLieu).filter(NguyenLieu.maNL.in_(seen_ids)).all()
        }
        rows = []
        for idx, (ma_nl, sl) in enumerate(parsed_items, start=1):
            nl = nl_map.get(ma_nl)
            if nl is None:
                continue
            sl_str = format(sl.normalize(), "f")
            rows.append((idx, nl.tenNL, nl.donVi, sl_str))

        if not rows:
            flash("Không tìm thấy mặt hàng hợp lệ để xuất PDF.", "danger")
            return redirect(url_for("kho.tao_phieu_nhap"))

        ngay_vn = ngay_dt.strftime("%d/%m/%Y")
        ngay_file = ngay_dt.strftime("%Y-%m-%d")
        buf = _build_phieu_nhap_pdf(ngay_vn, current_user.tenDangNhap, rows)
        return send_file(
            buf,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"Phieu_nhap_kho_{ngay_file}.pdf",
        )

    @expose("/phieu-nhap/<int:ma_phieu>")
    def xem_phieu_nhap(self, ma_phieu: int):
        phieu = dao.get_phieu_nhap_kho(ma_phieu)
        if phieu is None:
            abort(404)
        return self.render("admin/phieu-nhap-xem.html", phieu=phieu, active_tab="phieu")


class ThongKeView(AdminOnlyMixin, BaseView):
    """Màn hình Báo cáo - Thống kê doanh thu & tỷ lệ món bán chạy (kèm biểu đồ Chart.js)."""

    @expose("/")
    def index(self):
        time_mode = request.args.get("time", "day")
        if time_mode not in ("day", "month"):
            time_mode = "day"
        month_param = request.args.get("month")
        kw = (request.args.get("kw") or "").strip()[:100]

        norm_month, rev_summary, rev_rows = dao.thong_ke_doanh_thu(time_mode=time_mode, month_str=month_param)
        _, total_sold_qty, prod_rows = dao.thong_ke_mon_ban_chay(month_str=norm_month, kw=kw)

        return self.render(
            "admin/thong-ke.html",
            time_mode=time_mode,
            month=norm_month,
            kw=kw,
            rev_summary=rev_summary,
            revenue_times=rev_rows,
            revenue_products=prod_rows,
            total_sold_qty=total_sold_qty,
        )


class DanhMucAdminView(SecureModelViewMixin, AdminOnlyMixin, ModelView):
    """Quản lý danh mục nhóm món."""

    column_list = ("maDM", "tenDM")
    form_columns = ("tenDM",)
    column_searchable_list = ("tenDM",)
    column_labels = {"maDM": "Mã DM", "tenDM": "Tên danh mục"}

    def on_model_change(self, form, model, is_created):
        model.tenDM = (model.tenDM or "").strip()
        if not model.tenDM:
            raise ValidationError("Tên danh mục không được để trống.")


class MonAnAdminView(SecureModelViewMixin, AdminOnlyMixin, ModelView):
    """Quản lý món ăn / thức uống kèm link ảnh sản phẩm."""

    column_list = ("maMon", "hinhAnh", "tenMon", "danh_muc", "donViTinh", "gia", "active")
    form_columns = ("tenMon", "danh_muc", "donViTinh", "gia", "hinhAnh", "active")
    column_searchable_list = ("tenMon",)
    column_filters = ("active", "danh_muc")
    column_default_sort = ("maMon", False)
    column_labels = {
        "maMon": "Mã món",
        "hinhAnh": "Hình ảnh",
        "tenMon": "Tên món",
        "danh_muc": "Danh mục",
        "donViTinh": "Đơn vị tính",
        "gia": "Đơn giá (VNĐ)",
        "active": "Đang phục vụ",
    }

    @staticmethod
    def _format_thumb(view, context, model, name):
        src = escape(model.anh_hien_thi)
        alt = escape(model.tenMon)
        return Markup(
            f'<img src="{src}" alt="{alt}" '
            'style="width:48px;height:48px;object-fit:cover;border-radius:8px;border:1px solid #ebd9c6;">'
        )

    column_formatters = {"hinhAnh": _format_thumb}

    def on_model_change(self, form, model, is_created):
        model.tenMon = (model.tenMon or "").strip()
        model.donViTinh = (model.donViTinh or "").strip()
        model.hinhAnh = (model.hinhAnh or "").strip() or ANH_MAC_DINH
        if not model.tenMon:
            raise ValidationError("Tên món không được để trống.")
        if not model.donViTinh:
            raise ValidationError("Đơn vị tính không được để trống.")
        if model.gia is None or Decimal(str(model.gia)) <= 0:
            raise ValidationError("Đơn giá món phải lớn hơn 0.")


class QuyDinhAdminView(SecureModelViewMixin, AdminOnlyMixin, ModelView):
    """Quản lý quy định tỷ lệ phí phục vụ (%) và số loại món tối đa mỗi đơn."""

    column_list = ("maQD", "phiPhucVu", "soMonToiDa")
    form_columns = ("phiPhucVu", "soMonToiDa")
    can_delete = False
    column_labels = {
        "maQD": "Mã QĐ",
        "phiPhucVu": "Phí phục vụ (%)",
        "soMonToiDa": "Số món tối đa / đơn",
    }

    def on_model_change(self, form, model, is_created):
        if model.phiPhucVu is None or Decimal(str(model.phiPhucVu)) < 0 or Decimal(str(model.phiPhucVu)) > 100:
            raise ValidationError("Phí phục vụ phải nằm trong khoảng từ 0% đến 100%.")
        if model.soMonToiDa is None or int(model.soMonToiDa) < 1:
            raise ValidationError("Số món tối đa mỗi hóa đơn phải từ 1 trở lên.")


class AccountAdminView(SecureModelViewMixin, AdminOnlyMixin, ModelView):
    """Quản lý tài khoản nhiều vai trò (ADMIN, NHAN_VIEN, THU_NGAN, KHACH_HANG)."""

    can_create = True
    can_edit = True
    can_delete = True

    column_list = (
        "maND",
        "tenDangNhap",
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
        from sqlalchemy import func, inspect as sa_inspect, or_, select

        model.tenDangNhap = (model.tenDangNhap or "").strip()
        if not model.tenDangNhap:
            raise ValidationError("Tên đăng nhập không được để trống.")

        if not is_created and model.maND is not None:
            role_hist = sa_inspect(model).attrs.vaiTro.history
            if role_hist.deleted and role_hist.deleted[0] != model.vaiTro:
                with self.session.no_autoflush:
                    hd_refs = self.session.scalar(
                        select(func.count(HoaDon.maHD)).where(
                            or_(
                                HoaDon.maNV == model.maND,
                                HoaDon.maThuNgan == model.maND,
                                HoaDon.maKH == model.maND,
                            )
                        )
                    ) or 0
                    pn_refs = self.session.scalar(
                        select(func.count(PhieuNhapKho.maPhieu)).where(
                            PhieuNhapKho.maNguoiLap == model.maND
                        )
                    ) or 0
                if (hd_refs + pn_refs) > 0:
                    raise ValidationError(
                        "Không thể thay đổi vai trò của người dùng đã phát sinh hóa đơn hoặc phiếu nhập."
                    )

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
thong_ke_view = ThongKeView(name="Thống kê", endpoint="thongke", url="/admin/thong-ke")
danh_muc_view = DanhMucAdminView(DanhMuc, db.session, name="Danh mục", endpoint="danhmuc", url="/admin/danhmuc")
mon_an_view = MonAnAdminView(MonAn, db.session, name="Thực đơn", endpoint="monan", url="/admin/monan")
quy_dinh_view = QuyDinhAdminView(QuyDinh, db.session, name="Quy định", endpoint="quydinh", url="/admin/quydinh")
account_view = AccountAdminView(
    NguoiDung,
    db.session,
    name="Tài khoản",
    endpoint="nguoidung",
    url="/admin/nguoidung",
)

admin_site.add_view(kho_view)
admin_site.add_view(thong_ke_view)
admin_site.add_view(danh_muc_view)
admin_site.add_view(mon_an_view)
admin_site.add_view(quy_dinh_view)
admin_site.add_view(account_view)
admin_site.add_link(MenuLink(name="Về trang chủ Web", url="/"))

for _rule in app.url_map.iter_rules():
    if _rule.endpoint.startswith(("admin.", "kho.", "thongke.", "danhmuc.", "monan.", "quydinh.", "nguoidung.")):
        _rule.strict_slashes = False
app.url_map.update()

__all__ = [
    "admin_site",
    "kho_view",
    "thong_ke_view",
    "danh_muc_view",
    "mon_an_view",
    "quy_dinh_view",
    "account_view",
    "AccountAdminView",
    "is_safe_next_url",
    "SecureModelViewMixin",
    "AdminOnlyMixin",
]
