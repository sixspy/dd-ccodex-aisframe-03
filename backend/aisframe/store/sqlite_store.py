"""SQLite 连接封装。"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from aisframe.store.schema import SCHEMA_SQL


class SqliteStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._conn: sqlite3.Connection | None = None
        # 单连接跨线程并发写入会掀翻进程，读写均经同一把可重入锁。
        self._lock = threading.RLock()

    def connect(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self._conn = sqlite3.connect(
                    str(self.path), check_same_thread=False, timeout=30.0
                )
                self._conn.row_factory = sqlite3.Row
                self._conn.executescript(SCHEMA_SQL)
                _migrate(self._conn)
            return self._conn

    @contextmanager
    def transaction(self):
        """以连接级锁包住“执行 + 提交”，供仓储层并发安全地使用。"""
        conn = self.connect()
        with self._lock:
            yield conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


def _migrate(conn: sqlite3.Connection) -> None:
    """补齐旧库缺失的列，避免已有 /data 卷升级后写入失败。"""
    _ensure_column(conn, "ingest_jobs", "trunc_reject_count", "INTEGER NOT NULL DEFAULT 0")


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    names = {row["name"] for row in rows}
    if column not in names:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        conn.commit()
