"""Khởi tạo ứng dụng Flask, SQLAlchemy, LoginManager và CSRFProtect cho CAFE ZQ.

Lưu ý kiến trúc:
- KHÔNG import cafeshq.index tại đây để tránh import vòng.
- Điểm vào duy nhất của ứng dụng là `cafeshq.index`.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(PROJECT_ROOT / ".env", override=False)


def build_mysql_uri(include_db: bool = True, db_name_override: str | None = None) -> str:
    """Xây dựng chuỗi kết nối MySQL (PyMySQL) với thông tin đăng nhập đã URL-encode."""
    db_host = os.getenv("DB_HOST", "127.0.0.1").strip() or "127.0.0.1"
    db_port_raw = os.getenv("DB_PORT", "3306").strip() or "3306"
    try:
        db_port = int(db_port_raw)
    except ValueError as exc:
        raise RuntimeError(f"DB_PORT không hợp lệ: {db_port_raw!r}") from exc

    db_user = os.getenv("DB_USER", "root").strip()
    db_password = os.getenv("DB_PASSWORD", "")

    encoded_user = quote_plus(db_user)
    encoded_password = quote_plus(db_password)
    auth_part = f"{encoded_user}:{encoded_password}" if db_password != "" else encoded_user

    if not include_db:
        return f"mysql+pymysql://{auth_part}@{db_host}:{db_port}/?charset=utf8mb4"

    is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"
    if db_name_override is not None:
        target_db = db_name_override.strip()
    elif is_testing:
        target_db = os.getenv("DB_NAME_TEST", "quanlyquancafe_v2_test").strip()
    else:
        target_db = os.getenv("DB_NAME", "quanlyquancafe_v2").strip()

    if not target_db:
        env_key = "DB_NAME_TEST" if is_testing else "DB_NAME"
        raise RuntimeError(f"Thiếu biến môi trường {env_key} cho tên cơ sở dữ liệu.")

    return f"mysql+pymysql://{auth_part}@{db_host}:{db_port}/{target_db}?charset=utf8mb4"


def get_configured_db_name() -> str:
    """Trả về tên database hiện hành (theo APP_ENV)."""
    is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"
    if is_testing:
        return os.getenv("DB_NAME_TEST", "quanlyquancafe_v2_test").strip()
    return os.getenv("DB_NAME", "quanlyquancafe_v2").strip()


def _configure_app(flask_app: Flask) -> None:
    """Đọc và kiểm tra cấu hình bắt buộc từ biến môi trường."""
    is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"

    secret_key = os.getenv("SECRET_KEY", "").strip()
    if not secret_key:
        raise RuntimeError(
            "Lỗi cấu hình: Thiếu biến môi trường SECRET_KEY! "
            "Vui lòng tạo file .env (từ .env.example) và thiết lập SECRET_KEY trước khi khởi động."
        )

    cookie_secure = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"

    flask_app.config["SECRET_KEY"] = secret_key
    flask_app.config["SQLALCHEMY_DATABASE_URI"] = build_mysql_uri(include_db=True)
    flask_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    flask_app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    flask_app.config["SESSION_COOKIE_SECURE"] = cookie_secure
    flask_app.config["SESSION_COOKIE_HTTPONLY"] = True
    flask_app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    flask_app.config["REMEMBER_COOKIE_SECURE"] = cookie_secure
    flask_app.config["REMEMBER_COOKIE_HTTPONLY"] = True
    flask_app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"

    if is_testing:
        flask_app.config["TESTING"] = True
        flask_app.config["WTF_CSRF_ENABLED"] = False
    else:
        flask_app.config["TESTING"] = False
        flask_app.config["WTF_CSRF_ENABLED"] = True


app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
_configure_app(app)

db = SQLAlchemy(app)

login = LoginManager(app)
login.login_view = "signin"
login.login_message = "Vui lòng đăng nhập để tiếp tục."
login.login_message_category = "warning"

csrf = CSRFProtect(app)
