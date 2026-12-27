"""Read-only SQLAlchemy database access."""

from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote
from uuid import UUID

import sqlglot
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlglot import exp

MAX_RESULT_ROWS = 20
SUPPORTED_DIALECTS = {"sqlite", "postgresql", "mysql"}
_MUTATING_EXPRESSIONS = (
    exp.Delete,
    exp.Drop,
    exp.Insert,
    exp.Merge,
    exp.Update,
    exp.Into,
    exp.Lock,
)


def _require_existing_sqlite_file(url: URL) -> None:
    database = url.database
    if database in (None, "", ":memory:"):
        return

    uri = str(url.query.get("uri", "")).lower() in {"1", "true", "yes", "on"}
    if uri and database.startswith("file:"):
        database = unquote(database[5:])
        if database in ("", ":memory:") or url.query.get("mode") == "memory":
            return

    if not Path(database).is_file():
        raise FileNotFoundError(
            f"SQLite database path is not an existing file: {database}"
        )


def normalize_database_url(value: str | URL) -> URL:
    """Validate a supplied SQLAlchemy URL and select bundled database drivers."""
    try:
        url = make_url(value) if isinstance(value, str) else value
    except (SQLAlchemyError, ValueError) as error:
        raise ValueError("The database URL is invalid.") from error

    dialect = url.get_backend_name()
    drivers = {
        "sqlite": "sqlite+pysqlite",
        "postgresql": "postgresql+psycopg",
        "mysql": "mysql+pymysql",
    }
    if dialect not in SUPPORTED_DIALECTS:
        raise ValueError(
            f"Unsupported database type '{dialect}'. Choose SQLite, PostgreSQL, or MySQL."
        )
    return url.set(drivername=drivers[dialect])


def validate_read_query(query: str, dialect: str) -> str:
    """Accept exactly one SELECT AST and reject data-changing constructs."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Enter one non-empty SELECT query.")
    try:
        sqlglot_dialect = "postgres" if dialect == "postgresql" else dialect
        statements = sqlglot.parse(query, read=sqlglot_dialect)
    except sqlglot.errors.ParseError as error:
        raise ValueError("The query is not valid SQL for this database.") from error

    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Only one SQL statement is allowed per query.")
    statement = statements[0]
    if not isinstance(statement, exp.Query):
        raise ValueError("Only read-only SELECT queries are allowed.")
    if any(isinstance(node, _MUTATING_EXPRESSIONS) for node in statement.walk()):
        raise ValueError("Only read-only SELECT queries are allowed.")
    return query.strip()


class Database:
    """A database connection configured for read-only queries."""

    def __init__(self, url: str | URL) -> None:
        self.url = normalize_database_url(url)
        self.dialect = self.url.get_backend_name()
        if self.dialect == "sqlite":
            _require_existing_sqlite_file(self.url)
        self.engine = create_engine(
            self.url,
            pool_pre_ping=True,
            hide_parameters=True,
        )
        if self.dialect == "sqlite":
            event.listen(self.engine, "connect", self._enable_sqlite_read_only)

    @staticmethod
    def _enable_sqlite_read_only(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA query_only = ON")
        finally:
            cursor.close()

    @contextmanager
    def _read_only_connection(self):
        with self.engine.connect() as connection:
            with connection.begin():
                if self.dialect in {"postgresql", "mysql"}:
                    connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                yield connection

    def test_connection(self) -> None:
        with self._read_only_connection() as connection:
            connection.execute(text("SELECT 1"))

    def get_database_schema(self) -> dict:
        """Return table columns and foreign-key relationships."""
        with self._read_only_connection() as connection:
            inspector = inspect(connection)
            schema = []
            for table_name in inspector.get_table_names():
                columns = inspector.get_columns(table_name)
                primary_key_columns = set(
                    inspector.get_pk_constraint(table_name).get("constrained_columns")
                    or []
                )
                foreign_keys = []
                for foreign_key in inspector.get_foreign_keys(table_name):
                    local_columns = foreign_key.get("constrained_columns") or []
                    referenced_columns = foreign_key.get("referred_columns") or []
                    foreign_keys.extend(
                        {
                            "column": local_column,
                            "references_table": foreign_key["referred_table"],
                            "references_column": referenced_column,
                        }
                        for local_column, referenced_column in zip(
                            local_columns, referenced_columns
                        )
                    )
                schema.append(
                    {
                        "table": table_name,
                        "columns": [
                            {
                                "name": column["name"],
                                "type": str(column["type"]),
                                "nullable": bool(column["nullable"]),
                                "primary_key": column["name"] in primary_key_columns,
                            }
                            for column in columns
                        ],
                        "foreign_keys": foreign_keys,
                    }
                )
            return {"tables": schema}

    @staticmethod
    def _serialize_value(value):
        if isinstance(value, (bytes, bytearray, memoryview)):
            return bytes(value).hex()
        if isinstance(value, (date, datetime, time)):
            return value.isoformat()
        if isinstance(value, (Decimal, UUID)):
            return str(value)
        return value

    def run_query(self, query: str) -> dict:
        """Execute one SELECT in a read-only transaction and return at most 20 rows."""
        query = validate_read_query(query, self.dialect)
        with self._read_only_connection() as connection:
            result = connection.execute(text(query))
            columns = list(result.keys())
            rows = result.fetchmany(MAX_RESULT_ROWS + 1)
            return {
                "columns": columns,
                "rows": [
                    [self._serialize_value(value) for value in row]
                    for row in rows[:MAX_RESULT_ROWS]
                ],
                "truncated": len(rows) > MAX_RESULT_ROWS,
            }

    def close(self) -> None:
        self.engine.dispose()

    def tool_definitions(self) -> list[dict]:
        return [
            {
                "function_declarations": [
                    {
                        "name": "get_database_schema",
                        "description": (
                            f"Inspect the {self.dialect} database structure. Returns "
                            "table names, columns, data types, primary keys, and "
                            "foreign-key relationships. Does not return table records."
                        ),
                    },
                    {
                        "name": "run_query",
                        "description": (
                            f"Run one read-only {self.dialect} SQL SELECT query. "
                            "Use real table and column names from the schema. "
                            f"Results are limited to {MAX_RESULT_ROWS} rows."
                        ),
                        "parameters": {
                            "type": "OBJECT",
                            "properties": {
                                "query": {
                                    "type": "STRING",
                                    "description": (
                                        "A single SELECT statement. Do not include "
                                        "markdown fences or multiple statements."
                                    ),
                                }
                            },
                            "required": ["query"],
                        },
                    },
                ]
            }
        ]

    def tool_functions(self) -> dict:
        return {
            "get_database_schema": self.get_database_schema,
            "run_query": self.run_query,
        }
