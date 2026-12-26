import os
from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL


load_dotenv()

DB_FILE = Path(__file__).resolve().with_name("store.db")
DATABASE_URL = os.getenv("DATABASE_URL")
DATABASE_URL = DATABASE_URL or URL.create(
    "sqlite+pysqlite",
    database=str(DB_FILE),
)
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
DATABASE_DIALECT = engine.dialect.name
SUPPORTED_DIALECTS = {"sqlite", "postgresql", "mysql"}
MAX_RESULT_ROWS = 20

if DATABASE_DIALECT not in SUPPORTED_DIALECTS:
    raise ValueError(
        f"Unsupported database dialect '{DATABASE_DIALECT}'. "
        f"Choose one of: {', '.join(sorted(SUPPORTED_DIALECTS))}."
    )


if DATABASE_DIALECT == "sqlite":

    @event.listens_for(engine, "connect")
    def _enable_sqlite_read_only(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA query_only = ON")
        cursor.close()


@contextmanager
def _read_only_connection():
    with engine.connect() as connection:
        with connection.begin():
            if DATABASE_DIALECT in {"postgresql", "mysql"}:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            yield connection


def get_database_schema() -> dict:
    """Return table columns and foreign-key relationships without reading records."""
    with _read_only_connection() as connection:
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


def _serialize_value(value):
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    return value


def run_query(query: str) -> dict:
    """Execute one read-only SELECT query and return at most 20 rows."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty SQL SELECT statement.")

    query = query.strip()
    first_keyword = query.split(None, 1)[0].upper()
    if first_keyword not in {"SELECT", "WITH"}:
        raise ValueError("Only read-only SELECT queries are allowed.")

    with _read_only_connection() as connection:
        result = connection.execute(text(query))
        columns = list(result.keys())
        rows = result.fetchmany(MAX_RESULT_ROWS + 1)
        truncated = len(rows) > MAX_RESULT_ROWS

        return {
            "columns": columns,
            "rows": [
                [_serialize_value(value) for value in row]
                for row in rows[:MAX_RESULT_ROWS]
            ],
            "truncated": truncated,
        }


TOOLS = [
    {
        "function_declarations": [
            {
                "name": "get_database_schema",
                "description": (
                    f"Inspect the {DATABASE_DIALECT} database structure. Returns "
                    "table names, columns, data types, primary keys, and "
                    "foreign-key relationships. Call before querying when the "
                    "schema is not yet known. Does not return table records."
                ),
            },
            {
                "name": "run_query",
                "description": (
                    f"Run one read-only {DATABASE_DIALECT} SQL SELECT query. "
                    "Use real table and column names from get_database_schema. "
                    "Database access is read-only, and results are limited to "
                    f"{MAX_RESULT_ROWS} rows. Use aggregate queries such as "
                    "COUNT(*) when a total is requested."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "query": {
                            "type": "STRING",
                            "description": (
                                "A single SELECT statement in the active database "
                                "dialect. Use only tables and columns listed by "
                                "get_database_schema. Do not include markdown "
                                "fences or multiple statements."
                            ),
                        }
                    },
                    "required": ["query"],
                },
            },
        ]
    }
]


TOOL_FUNCTIONS = {
    "get_database_schema": get_database_schema,
    "run_query": run_query,
}
