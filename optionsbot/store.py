"""The bot's data: one database file, data/market.db, kept on this PC and never uploaded.

first_seen is when this PC first had each row. Training needs it, because a model must only be shown
what was known at the time. History carries the day it was downloaded, not the day it was published.
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL NOT NULL,
    adj_close REAL, volume INTEGER, first_seen TEXT NOT NULL,
    PRIMARY KEY (symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS series (
    name TEXT, date TEXT, value REAL NOT NULL, first_value REAL NOT NULL, first_seen TEXT NOT NULL,
    PRIMARY KEY (name, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS headlines (
    id INTEGER PRIMARY KEY, url TEXT UNIQUE NOT NULL, source TEXT NOT NULL, title TEXT NOT NULL,
    summary TEXT NOT NULL, published TEXT, first_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scores (
    headline_id INTEGER NOT NULL REFERENCES headlines (id), reader TEXT NOT NULL,
    direction INTEGER, impact INTEGER, scored_at TEXT NOT NULL,
    PRIMARY KEY (headline_id, reader)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS jobs (
    name TEXT PRIMARY KEY, last_try REAL NOT NULL, last_ok REAL, fails INTEGER NOT NULL,
    problem TEXT, etag TEXT, modified TEXT) WITHOUT ROWID;
"""


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path=DATA / "market.db"):
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode = WAL")  # lets status.bat read while the collector writes
    db.executescript(SCHEMA)
    return db


def save_prices(db, symbol, rows):
    """rows: (date, open, high, low, close, adj_close, volume). Returns how many days are new."""
    count = lambda: db.execute("SELECT COUNT(*) FROM prices WHERE symbol = ?", (symbol,)).fetchone()[0]
    before, now = count(), utc_now()
    db.executemany(
        """INSERT INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (symbol, date) DO UPDATE SET open = excluded.open, high = excluded.high,
           low = excluded.low, close = excluded.close, adj_close = excluded.adj_close,
           volume = excluded.volume""",
        [(symbol, *row, now) for row in rows])
    return count() - before


def save_series(db, name, rows):
    """rows: (date, value). These numbers get revised, so the first value seen is kept next to the latest."""
    count = lambda: db.execute("SELECT COUNT(*) FROM series WHERE name = ?", (name,)).fetchone()[0]
    before, now = count(), utc_now()
    db.executemany(
        """INSERT INTO series VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (name, date) DO UPDATE SET value = excluded.value""",
        [(name, date, value, value, now) for date, value in rows])
    return count() - before
