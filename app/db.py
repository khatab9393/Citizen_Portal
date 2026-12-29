import os
import sqlite3

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "data", "egov.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS citizens(
  id INTEGER PRIMARY KEY, national_no TEXT UNIQUE, pin TEXT, name TEXT, birth_date TEXT);
CREATE TABLE IF NOT EXISTS documents(
  id INTEGER PRIMARY KEY, citizen_id INTEGER, type TEXT,
  number TEXT, issue_date TEXT, expiry_date TEXT,
  UNIQUE(citizen_id, type));
CREATE TABLE IF NOT EXISTS offices(
  id INTEGER PRIMARY KEY, name TEXT, city TEXT, services TEXT);
CREATE TABLE IF NOT EXISTS slots(
  id INTEGER PRIMARY KEY, office_id INTEGER, starts_at TEXT, booked_by INTEGER);
CREATE TABLE IF NOT EXISTS appointments(
  id INTEGER PRIMARY KEY, citizen_id INTEGER, service TEXT,
  slot_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, citizen_id INTEGER, message TEXT,
  created_at TEXT, read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS activity(
  id INTEGER PRIMARY KEY, at TEXT, actor TEXT, action TEXT, detail TEXT);
"""


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    c = get_conn()
    try:
        c.executescript(SCHEMA)
        c.commit()
    finally:
        c.close()


def q(sql, args=()):
    c = get_conn()
    try:
        return [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def ex(sql, args=()):
    """Run a write. Returns (rowcount, lastrowid)."""
    c = get_conn()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.rowcount, cur.lastrowid
    finally:
        c.close()
