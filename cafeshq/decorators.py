"""Các decorator kiểm tra xác thực và phân quyền người dùng cho CAFE ZQ."""

from __future__ import annotations

from functools import wraps
from typing import Callable
from urllib.parse import urlsplit

from flask import abort, redirect, request, url_for
from flask_login import current_user

from cafeshq.models import VaiTro


def is_safe_next_url(target: str | None) -> bool:
    """Kiểm tra tham số `next` là đường dẫn nội bộ an toàn (chặn Open Redirect)."""
    if not target:
        return False
    target = target.strip()
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    parsed = urlsplit(target)
    return parsed.scheme == "" and parsed.netloc == ""


def _build_next_path() -> str | None:
    """GET: quay lại chính trang đang mở. POST: quay lại trang trước (referrer nội bộ) vì endpoint POST không mở bằng GET được."""
    if request.method == "GET":
        next_path = request.full_path if request.query_string else request.path
        return next_path.rstrip("?")
    ref = request.referrer
    if ref:
        parts = urlsplit(ref)
        if parts.netloc == request.host:
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            if is_safe_next_url(path):
                return path
    return None


def get_default_redirect_for_user(user) -> str:
    """Đường dẫn mặc định sau khi đăng nhập theo vai trò."""
    if getattr(user, "vaiTro", None) == VaiTro.ADMIN:
        return "/admin/"
    if getattr(user, "vaiTro", None) == VaiTro.KHACH_HANG:
        return url_for("menu")
    return url_for("index")


def role_required(*roles: str) -> Callable:
    """Yêu cầu người dùng đã đăng nhập và có vai trò thuộc `roles`.

    - Chưa đăng nhập: chuyển hướng tới trang `signin` kèm tham số `next`.
    - Đã đăng nhập nhưng sai vai trò: trả lỗi HTTP 403 Forbidden.
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                next_path = _build_next_path()
                if next_path:
                    return redirect(url_for("signin", next=next_path))
                return redirect(url_for("signin"))

            if roles and current_user.vaiTro not in roles:
                abort(403)

            return func(*args, **kwargs)

        return wrapper

    return decorator


def anonymous_user(func: Callable) -> Callable:
    """Chặn người dùng đã đăng nhập truy cập lại trang đăng nhập / đăng ký."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        if current_user.is_authenticated:
            return redirect(get_default_redirect_for_user(current_user))
        return func(*args, **kwargs)

    return wrapper
