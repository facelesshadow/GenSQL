"""Read-only SQLite access and the SQL validity layer."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SQLValidationError(ValueError):
    """Raised when a query is outside the Text2SQL read-only contract."""


@dataclass(frozen=True)
class ValidatedSQL:
    sql: str
    limit: int


FORBIDDEN_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|VACUUM|ATTACH|DETACH|PRAGMA|"
    r"REINDEX|ANALYZE|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE)\b",
    re.IGNORECASE,
)
# A wildcard must occupy a SELECT-list item (rather than, for example, being
# multiplication in `price * quantity`). It covers `SELECT *`, `SELECT t.*`,
# and wildcard items after a comma.
SELECT_STAR = re.compile(
    r"(?:\bSELECT\b|,)\s*(?:DISTINCT\s+)?(?:[A-Za-z_][\w]*\.)?\*\s*(?:,|FROM\b)",
    re.IGNORECASE,
)
LIMIT = re.compile(r"\bLIMIT\s+(\d+)\b", re.IGNORECASE)


def validate_sql(sql: str, max_rows: int = 100) -> ValidatedSQL:
    """Allow one SELECT/WITH statement, reject stars and cap its result set.

    This function is the mandatory gate for every database call, including
    exploration performed by the schema and query-generation agents.
    """
    if not sql or not sql.strip():
        raise SQLValidationError("Query is empty.")
    if max_rows < 1:
        raise ValueError("max_rows must be positive")

    normalized = sql.strip()
    if "--" in normalized or "/*" in normalized or "*/" in normalized:
        raise SQLValidationError("SQL comments are not allowed.")
    if normalized.endswith(";"):
        normalized = normalized[:-1].rstrip()
    if ";" in normalized:
        raise SQLValidationError("Only one SQL statement is allowed.")
    if not re.match(r"^(SELECT|WITH)\b", normalized, re.IGNORECASE):
        raise SQLValidationError("Only SELECT queries and read-only CTEs are allowed.")
    if FORBIDDEN_KEYWORDS.search(normalized):
        raise SQLValidationError("Query contains a non-read SQL operation.")
    if SELECT_STAR.search(normalized):
        raise SQLValidationError("SELECT * and table.* are not allowed; name columns explicitly.")

    limit_match = LIMIT.search(normalized)
    if limit_match:
        requested = int(limit_match.group(1))
        if requested > max_rows:
            normalized = (
                normalized[: limit_match.start(1)] + str(max_rows) + normalized[limit_match.end(1) :]
            )
        return ValidatedSQL(normalized, min(requested, max_rows))
    return ValidatedSQL(f"{normalized}\nLIMIT {max_rows}", max_rows)


class SQLiteReadOnlyDB:
    """A SQLite database facade that cannot open the file for writing."""

    def __init__(self, database_path: str | Path, max_rows: int = 100):
        self.path = Path(database_path).resolve()
        self.max_rows = max_rows
        if not self.path.is_file():
            raise FileNotFoundError(f"SQLite database not found: {self.path}")

    def execute(self, sql: str) -> dict[str, Any]:
        checked = validate_sql(sql, self.max_rows)
        # `Path.as_uri()` escapes characters such as `#` and spaces. Building
        # `file:<path>` by string concatenation incorrectly treats `#` as a URI
        # fragment and can open the wrong file (or fail altogether).
        uri = f"{self.path.as_uri()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            connection.row_factory = sqlite3.Row
            cursor = connection.execute(checked.sql)
            rows = [dict(row) for row in cursor.fetchall()]
            columns = [description[0] for description in cursor.description or []]
        return {"sql": checked.sql, "columns": columns, "rows": rows, "row_count": len(rows)}

    def explain(self, sql: str) -> None:
        """Parse and resolve a guarded query without fetching its rows."""
        checked = validate_sql(sql, self.max_rows)
        uri = f"{self.path.as_uri()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            connection.execute(f"EXPLAIN QUERY PLAN {checked.sql}").fetchall()

    def schema_catalog(self) -> str:
        """Return a compact authoritative schema through the guarded query path."""
        result = self.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        )
        descriptions = []
        for row in result["rows"]:
            ddl = row["sql"] or ""
            candidates = re.findall(
                r"(?:^|[,(])\s*(?:\[([^\]]+)\]|([A-Za-z_][\w]*))\s+[A-Za-z]+",
                ddl,
                re.MULTILINE | re.IGNORECASE,
            )
            columns = [
                bracketed or bare
                for bracketed, bare in candidates
                if (bracketed or bare).upper() not in {
                    "CREATE", "CONSTRAINT", "FOREIGN", "PRIMARY", "UNIQUE", "CHECK", "ON", "REFERENCES"
                }
            ]
            foreign_keys = re.findall(
                r"FOREIGN KEY\s*\(\[([^\]]+)\]\)\s*REFERENCES\s*\[([^\]]+)\]\s*\(\[([^\]]+)\]\)",
                ddl,
                re.IGNORECASE,
            )
            line = f"TABLE {row['name']}; columns: {', '.join(columns)}"
            if foreign_keys:
                joins = ", ".join(f"{local} -> {table}.{remote}" for local, table, remote in foreign_keys)
                line += f"; foreign keys: {joins}"
            descriptions.append(line)
        return "\n".join(descriptions)
