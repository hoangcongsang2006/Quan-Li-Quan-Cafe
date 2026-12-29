"""Khởi tạo Flask app, SQLAlchemy, Flask-Login, Flask-Mail theo cấu trúc chuẩn ccapp."""

import os
from datetime import timedelta

from flask import Flask
from flask_login import LoginManager
from flask_mail import Mail
from flask_sqlalchemy import SQLAlchemy

from cafeapp import config_local
from cafeapp.config_local import BASE_DIR, PROJECT_ROOT, build_mysql_uri, get_configured_db_name

is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"
cookie_secure = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"
mail_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
mail_use_ssl = os.getenv("SMTP_USE_SSL", "").strip().lower() == "true" or mail_port == 465
mail_use_tls = (not mail_use_ssl) and os.getenv("SMTP_USE_TLS", "true").strip().lower() == "true"

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
app.secret_key = config_local.SECRET_KEY
app.config.update(
    SECRET_KEY=config_local.SECRET_KEY,
    SQLALCHEMY_DATABASE_URI=config_local.build_mysql_uri(include_db=True),
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 280},
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    TEMPLATES_AUTO_RELOAD=True,
    SEND_FILE_MAX_AGE_DEFAULT=0,
    PAGE_SIZE=config_local.PAGE_SIZE,
    SESSION_COOKIE_SECURE=cookie_secure,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    REMEMBER_COOKIE_DURATION=timedelta(days=30),
    REMEMBER_COOKIE_SECURE=cookie_secure,
    REMEMBER_COOKIE_HTTPONLY=True,
    REMEMBER_COOKIE_SAMESITE="Lax",
    TESTING=is_testing,
    MAIL_SERVER=os.getenv("SMTP_HOST", "").strip(),
    MAIL_PORT=mail_port,
    MAIL_USE_TLS=mail_use_tls,
    MAIL_USE_SSL=mail_use_ssl,
    MAIL_USERNAME=os.getenv("SMTP_USER", "").strip(),
    MAIL_PASSWORD=os.getenv("SMTP_PASSWORD", ""),
    MAIL_DEFAULT_SENDER=(
        os.getenv("SMTP_FROM", "").strip()
        or os.getenv("SMTP_USER", "").strip()
        or "noreply@cafeapp.local"
    ),
)

db = SQLAlchemy(app=app)
mail = Mail(app=app)
login = LoginManager(app=app)
login.login_view = "signin"
login.login_message = "Vui lòng đăng nhập để tiếp tục."
login.login_message_category = "warning"

__all__ = [
    "app",
    "db",
    "mail",
    "login",
    "config_local",
    "BASE_DIR",
    "PROJECT_ROOT",
    "build_mysql_uri",
    "get_configured_db_name",
]

from cafeapp import index, admin