"""Conexões SQLite curtas. Leitores usam modo somente leitura sobre o banco publicado."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = 3


def load_schema_sql() -> str:
    return resources.files("lattes_analytics.database").joinpath("schema.sql").read_text("utf-8")


def connect_for_build(path: Path) -> sqlite3.Connection:
    """Conexão de escrita para o banco temporário em construção (nunca o publicado)."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # Arquivo temporário só é publicado se a construção terminar íntegra.
    conn.execute("PRAGMA journal_mode = OFF")
    conn.execute("PRAGMA synchronous = OFF")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(load_schema_sql())
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


@contextmanager
def read_connection(path: Path) -> Iterator[sqlite3.Connection | None]:
    """Conexão curta somente leitura; produz None quando ainda não há banco publicado."""
    if not path.is_file():
        yield None
        return
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
    finally:
        conn.close()
