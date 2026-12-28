"""Kiểm thử bộ tách script SQL hiểu DELIMITER (không cần MySQL)."""

from pathlib import Path

import pytest

from cafeshq import BASE_DIR, dao


def test_tach_lenh_co_ban():
    sql = "CREATE TABLE a (id INT);\nINSERT INTO a VALUES (1);\n"
    assert dao.split_sql_script(sql) == ["CREATE TABLE a (id INT)", "INSERT INTO a VALUES (1)"]


def test_dau_cham_phay_trong_chuoi():
    sql = "INSERT INTO t VALUES ('a;b', \"c;d\");\nSELECT `x;y` FROM t;"
    stmts = dao.split_sql_script(sql)
    assert stmts == ["INSERT INTO t VALUES ('a;b', \"c;d\")", "SELECT `x;y` FROM t"]


def test_chuoi_co_nhay_escape():
    sql = "INSERT INTO t VALUES ('It''s; ok');\nINSERT INTO t VALUES ('a\\';b');"
    stmts = dao.split_sql_script(sql)
    assert len(stmts) == 2
    assert stmts[0] == "INSERT INTO t VALUES ('It''s; ok')"
    assert stmts[1] == "INSERT INTO t VALUES ('a\\';b')"


def test_delimiter_procedure_trigger():
    sql = """
CREATE TABLE t (id INT);
DELIMITER $$
CREATE PROCEDURE p()
BEGIN
    SELECT 1;
    SELECT 'x;y';
END$$
CREATE TRIGGER tg BEFORE INSERT ON t FOR EACH ROW
BEGIN
    SET NEW.id = 1;
END$$
DELIMITER ;
INSERT INTO t VALUES (2);
"""
    stmts = dao.split_sql_script(sql)
    assert len(stmts) == 4
    assert stmts[0] == "CREATE TABLE t (id INT)"
    assert stmts[1].startswith("CREATE PROCEDURE p()")
    assert "SELECT 1;" in stmts[1] and "SELECT 'x;y';" in stmts[1]
    assert stmts[1].endswith("END")
    assert stmts[2].startswith("CREATE TRIGGER tg")
    assert stmts[3] == "INSERT INTO t VALUES (2)"
    assert not any("DELIMITER" in s for s in stmts)


def test_comment_bi_bo_qua():
    sql = "-- chú thích; có dấu chấm phẩy\nSELECT 1; # comment;\n/* block; comment */ SELECT 2;"
    stmts = dao.split_sql_script(sql)
    assert len(stmts) == 2
    assert stmts[0] == "SELECT 1"
    assert stmts[1].endswith("SELECT 2")


def test_lenh_cuoi_khong_co_dau_ket_thuc():
    assert dao.split_sql_script("SELECT 1;\nSELECT 2") == ["SELECT 1", "SELECT 2"]


def test_chuoi_rong():
    assert dao.split_sql_script("") == []
    assert dao.split_sql_script("  \n -- chỉ có comment\n") == []


def test_schema_that_tach_duoc():
    sql = (Path(BASE_DIR) / "data" / "schema.sql").read_text(encoding="utf-8")
    stmts = dao.split_sql_script(sql)
    assert sum(1 for s in stmts if s.upper().startswith("CREATE TABLE")) == 9
    assert sum(1 for s in stmts if s.upper().startswith("CREATE PROCEDURE")) == 3
    assert sum(1 for s in stmts if s.upper().startswith("CREATE TRIGGER")) == 7
    assert not any(s.upper().startswith(("CREATE DATABASE", "USE ")) for s in stmts)


@pytest.mark.parametrize("name", ["quanly_cafe", "DB2026", "abc_123"])
def test_ten_database_hop_le(name):
    assert dao.validate_db_name(name) == name


@pytest.mark.parametrize("name", ["", "a-b", "x; DROP DATABASE y", "db`", "tên_db", "a b"])
def test_ten_database_khong_hop_le(name):
    with pytest.raises(ValueError):
        dao.validate_db_name(name)
