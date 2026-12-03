"""STEP 3: db.py - settings and the connection to your PostgreSQL server (port 5432 unless DB_PORT says otherwise).

Every query in this project passes values separately from the SQL (%s), so typed text can never become a command.
"""
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")                 # values already set in the terminal win over the file


def conninfo() -> str:
    if not os.environ.get("DB_PASSWORD"):
        raise RuntimeError(f"DB_PASSWORD is not set. Add the lines of env_case1.example to .env in {HERE}.")
    return make_conninfo(host=os.environ.get("DB_HOST", "127.0.0.1"), port=os.environ.get("DB_PORT", "5432"),
                         dbname=os.environ.get("DB_NAME", "cr3_case1"),
                         user=os.environ.get("DB_USER", "cr3_case1"), password=os.environ["DB_PASSWORD"],
                         connect_timeout=5)


def connect():
    """One connection for one piece of work: `with db.connect() as conn:` saves on success, undoes on an error."""
    return psycopg.connect(conninfo(), row_factory=dict_row)


def create_tables() -> None:
    with connect() as conn:
        conn.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
