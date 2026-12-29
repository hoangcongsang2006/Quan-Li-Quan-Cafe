"""Cấu hình pytest cho CAFE ZQ.

- Đặt APP_ENV=testing TRƯỚC khi import cafeapp (dùng DB_NAME_TEST, tắt CSRF).
- Database test được XÓA và TẠO LẠI mỗi lần chạy pytest (init-db --drop + seed).
- Mỗi test được làm sạch dữ liệu nghiệp vụ và nạp lại seed (giữ 4 tài khoản seed để tránh băm lại mật khẩu).
"""

from __future__ import annotations

import os

os.environ["APP_ENV"] = "testing"
os.environ.setdefault("SECRET_KEY", "cafezq-test-secret-key")

import pytest
from sqlalchemy import text

from cafeapp.index import app
from cafeapp import dao, db

PASSWORDS = {
    "admin": "Admin@123",
    "nhanvien": "NhanVien@123",
    "thungan": "ThuNgan@123",
    "khachhang": "KhachHang@123",
}

RESET_STATEMENTS = [
    "DELETE FROM chitiethoadon",
    "DELETE FROM hoadon",
    "DELETE FROM chitietphieunhap",
    "DELETE FROM phieunhapkho",
    "DELETE FROM monan",
    "DELETE FROM danhmuc",
    "DELETE FROM nguyenlieu",
    "DELETE FROM quydinh",
    "DELETE FROM nguoidung WHERE tenDangNhap NOT IN ('admin', 'nhanvien', 'thungan', 'khachhang')",
    "UPDATE nguoidung SET active = 1 WHERE active <> 1",
]


def sql_all(sql: str, **params):
    with app.app_context():
        rows = db.session.execute(text(sql), params).mappings().all()
        db.session.remove()
        return [dict(r) for r in rows]


def sql_one(sql: str, **params):
    rows = sql_all(sql, **params)
    return rows[0] if rows else None


def sql_scalar(sql: str, **params):
    with app.app_context():
        value = db.session.execute(text(sql), params).scalar()
        db.session.remove()
        return value


def sql_exec(sql: str, **params) -> None:
    """Thực thi câu lệnh ghi; lỗi thì rollback rồi ném lại ngoại lệ."""
    with app.app_context():
        try:
            db.session.execute(text(sql), params)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        finally:
            db.session.remove()


def user_id(username: str) -> int:
    return sql_scalar("SELECT maND FROM nguoidung WHERE tenDangNhap = :u", u=username)


def mon_id(ten: str) -> int:
    return sql_scalar("SELECT maMon FROM monan WHERE tenMon = :t", t=ten)


def nl_id(ten: str) -> int:
    return sql_scalar("SELECT maNL FROM nguyenlieu WHERE tenNL = :t", t=ten)


def qd_id() -> int:
    return sql_scalar("SELECT maQD FROM quydinh ORDER BY maQD DESC LIMIT 1")


def login(client, username: str, password: str | None = None, **extra):
    data = {"tenDangNhap": username, "matKhau": password if password is not None else PASSWORDS[username]}
    data.update(extra)
    return client.post("/signin", data=data)


def get_cart(client) -> dict:
    with client.session_transaction() as sess:
        return dict(sess.get("cart") or {})


@pytest.fixture(scope="session")
def database():
    test_db = os.getenv("DB_NAME_TEST", "quanlyquancafe_v2_test").strip()
    main_db = os.getenv("DB_NAME", "quanlyquancafe_v2").strip()
    if not test_db:
        pytest.exit("Thiếu DB_NAME_TEST trong .env - không chạy test để tránh ghi đè dữ liệu thật.", returncode=2)
    if test_db == main_db:
        pytest.exit("DB_NAME_TEST phải KHÁC DB_NAME (test sẽ xóa và tạo lại database).", returncode=2)
    with app.app_context():
        try:
            dao.init_database(db_name=test_db, drop=True)
            dao.seed_database()
        except Exception as exc:
            pytest.exit(f"Không khởi tạo được database test '{test_db}' trên MySQL: {exc}", returncode=3)
        finally:
            db.session.remove()
    yield


@pytest.fixture
def clean_db(database):
    with app.app_context():
        for stmt in RESET_STATEMENTS:
            db.session.execute(text(stmt))
        db.session.commit()
        dao.seed_database()
        db.session.remove()
    yield


@pytest.fixture
def client(clean_db):
    return app.test_client()


@pytest.fixture
def admin_client(client):
    login(client, "admin")
    return client


@pytest.fixture
def khach_client(client):
    login(client, "khachhang")
    return client
