import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def build_database_uri():
    url = os.environ.get("DATABASE_URL")
    if url:
        return url

    mysql_user = os.environ.get("MYSQL_USER")
    mysql_password = os.environ.get("MYSQL_PASSWORD", "")
    mysql_host = os.environ.get("MYSQL_HOST", "127.0.0.1")
    mysql_port = os.environ.get("MYSQL_PORT", "3306")
    mysql_db = os.environ.get("MYSQL_DATABASE")

    if mysql_user and mysql_db:
        password_part = f":{mysql_password}" if mysql_password else ""
        return f"mysql+pymysql://{mysql_user}{password_part}@{mysql_host}:{mysql_port}/{mysql_db}"

    return f"sqlite:///{BASE_DIR / 'attendance_portal.db'}"


def build_sqlalchemy_options():
    return {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }
