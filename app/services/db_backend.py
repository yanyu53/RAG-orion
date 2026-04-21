import os
import sqlite3
from contextlib import contextmanager

from app.config import settings


def is_mysql() -> bool:
    return settings.db_backend.lower() == "mysql"


def _mysql_connect():
    try:
        import pymysql
    except ImportError as exc:
        raise RuntimeError("缺少 pymysql 依赖，请先安装 requirements.txt") from exc
    return pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_database,
        charset="utf8mb4",
        autocommit=False,
        cursorclass=pymysql.cursors.Cursor,
    )


def _sqlite_connect():
    os.makedirs(os.path.dirname(settings.session_db_path), exist_ok=True)
    return sqlite3.connect(settings.session_db_path)


@contextmanager
def get_conn():
    conn = _mysql_connect() if is_mysql() else _sqlite_connect()
    try:
        yield conn
    finally:
        conn.close()

