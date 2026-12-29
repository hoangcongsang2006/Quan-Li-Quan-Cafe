"""Cấu hình kết nối CSDL và thông số cục bộ cho hệ thống Quản lý quán Cafe (giống ccapp/config_local.py)."""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

SECRET_KEY = os.getenv("SECRET_KEY", "").strip() or "cafeapp-secret-key-2026-cnpm"

DB_HOST = os.getenv("DB_HOST", "127.0.0.1").strip() or "127.0.0.1"
DB_PORT = int(os.getenv("DB_PORT", "3306").strip() or "3306")
DB_USER = os.getenv("DB_USER", "root").strip() or "root"
DB_PASSWORD = os.getenv("DB_PASSWORD", "root")
DB_NAME = os.getenv("DB_NAME", "quanlyquancafe").strip() or "quanlyquancafe"
DB_NAME_TEST = os.getenv("DB_NAME_TEST", "quanlyquancafe_v2_test").strip() or "quanlyquancafe_v2_test"

PAGE_SIZE = 8

VIETQR_BANK_ID = os.getenv("VIETQR_BANK_ID", "vcb").strip() or "vcb"
VIETQR_ACCOUNT_NO = os.getenv("VIETQR_ACCOUNT_NO", "0123456789").strip() or "0123456789"
VIETQR_ACCOUNT_NAME = os.getenv("VIETQR_ACCOUNT_NAME", "CAFE SHQ").strip() or "CAFE SHQ"


def get_configured_db_name() -> str:
    is_testing = os.getenv("APP_ENV", "").strip().lower() == "testing"
    if is_testing:
        return os.getenv("DB_NAME_TEST", DB_NAME_TEST).strip() or DB_NAME_TEST
    return os.getenv("DB_NAME", DB_NAME).strip() or DB_NAME


def build_mysql_uri(include_db: bool = True, db_name_override: str | None = None) -> str:
    host = os.getenv("DB_HOST", DB_HOST).strip() or DB_HOST
    port = int(os.getenv("DB_PORT", str(DB_PORT)).strip() or str(DB_PORT))
    user = quote_plus(os.getenv("DB_USER", DB_USER).strip() or DB_USER)
    pwd = quote_plus(os.getenv("DB_PASSWORD", DB_PASSWORD))
    auth = f"{user}:{pwd}" if pwd else user
    if not include_db:
        return f"mysql+pymysql://{auth}@{host}:{port}/?charset=utf8mb4"
    db_name = (db_name_override if db_name_override is not None else get_configured_db_name()).strip()
    return f"mysql+pymysql://{auth}@{host}:{port}/{db_name}?charset=utf8mb4"


DB_URI = build_mysql_uri(include_db=True)
