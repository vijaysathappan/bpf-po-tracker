from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading
from typing import Any, Iterator

from .config import settings

_lock = threading.RLock()
_thread_local = threading.local()
_custom_db: sqlite3.Connection | None = None
_active_db_path: str | None = None
_all_conns: list[sqlite3.Connection] = []


def dict_factory(cursor: sqlite3.Cursor, row: tuple[Any, ...]) -> dict[str, Any]:
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def open_database(db_path: str | None = None) -> sqlite3.Connection:
    target = db_path or settings.db_path
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False, isolation_level=None)
    conn.row_factory = dict_factory
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def get_db() -> sqlite3.Connection:
    if _custom_db is not None:
        return _custom_db

    target = _active_db_path or settings.db_path
    conn = getattr(_thread_local, "conn", None)
    conn_path = getattr(_thread_local, "path", None)
    if conn is None or conn_path != target:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        conn = open_database(target)
        _thread_local.conn = conn
        _thread_local.path = target
        with _lock:
            _all_conns.append(conn)
    return conn


def set_db(conn: sqlite3.Connection | None, *, db_path: str | None = None) -> None:
    global _custom_db, _active_db_path
    with _lock:
        _custom_db = conn
        _active_db_path = db_path
        if conn is not None:
            _thread_local.conn = conn
            _thread_local.path = ":custom:"


@contextmanager
def db_transaction(db: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Serialize write transactions safely across FastAPI threadpool workers."""
    with _lock:
        already_in_tx = db.in_transaction
        if not already_in_tx:
            db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            if not already_in_tx:
                db.execute("COMMIT")
        except Exception:
            if not already_in_tx and db.in_transaction:
                db.execute("ROLLBACK")
            raise


def close_db() -> None:
    global _custom_db, _active_db_path
    with _lock:
        if _custom_db is not None:
            try:
                _custom_db.close()
            except Exception:
                pass
            _custom_db = None
        for conn in _all_conns:
            try:
                conn.close()
            except Exception:
                pass
        _all_conns.clear()
        _active_db_path = None
        if hasattr(_thread_local, "conn"):
            delattr(_thread_local, "conn")
        if hasattr(_thread_local, "path"):
            delattr(_thread_local, "path")
