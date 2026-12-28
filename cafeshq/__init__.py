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


def get_configured_db_name():
    is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"
    key = "DB_NAME_TEST" if is_testing else "DB_NAME"
    default = "quanlyquancafe_v2_test" if is_testing else "quanlyquancafe_v2"
    return os.getenv(key, default).strip()


def build_mysql_uri(include_db=True, db_name_override=None):
    host = os.getenv("DB_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.getenv("DB_PORT", "3306").strip() or "3306")
    user = quote_plus(os.getenv("DB_USER", "root").strip())
    pwd = quote_plus(os.getenv("DB_PASSWORD", ""))
    auth = f"{user}:{pwd}" if pwd else user
    if not include_db:
        return f"mysql+pymysql://{auth}@{host}:{port}/?charset=utf8mb4"
    db_name = (db_name_override if db_name_override is not None else get_configured_db_name()).strip()
    return f"mysql+pymysql://{auth}@{host}:{port}/{db_name}?charset=utf8mb4"


secret_key = os.getenv("SECRET_KEY", "").strip()
if not secret_key:
    raise RuntimeError("Thiếu SECRET_KEY trong file .env!")

is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"
cookie_secure = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"), static_folder=str(BASE_DIR / "static"))
app.config.update(
    SECRET_KEY=secret_key,
    SQLALCHEMY_DATABASE_URI=build_mysql_uri(include_db=True),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 280},
    SESSION_COOKIE_SECURE=cookie_secure,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    REMEMBER_COOKIE_SECURE=cookie_secure,
    REMEMBER_COOKIE_HTTPONLY=True,
    REMEMBER_COOKIE_SAMESITE="Lax",
    TESTING=is_testing,
    WTF_CSRF_ENABLED=not is_testing,
)

db = SQLAlchemy(app)
login = LoginManager(app)
login.login_view = "signin"
login.login_message = "Vui lòng đăng nhập để tiếp tục."
login.login_message_category = "warning"
csrf = CSRFProtect(app)
