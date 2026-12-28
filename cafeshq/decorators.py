from functools import wraps
from urllib.parse import urlsplit

from flask import abort, redirect, request, url_for
from flask_login import current_user

from cafeshq.models import VaiTro


def is_safe_next_url(target):
    if not target or not target.strip().startswith("/") or target.strip().startswith("//") or "\\" in target:
        return False
    parsed = urlsplit(target.strip())
    return parsed.scheme == "" and parsed.netloc == ""


def get_default_redirect_for_user(user):
    role = getattr(user, "vaiTro", None)
    if role == VaiTro.ADMIN:
        return "/admin/"
    if role == VaiTro.KHACH_HANG:
        return url_for("menu")
    return url_for("index")


def role_required(*roles):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("signin", next=request.path))
            if roles and current_user.vaiTro not in roles:
                abort(403)
            return func(*args, **kwargs)
        return wrapper
    return decorator


def anonymous_user(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if current_user.is_authenticated:
            return redirect(get_default_redirect_for_user(current_user))
        return func(*args, **kwargs)
    return wrapper
