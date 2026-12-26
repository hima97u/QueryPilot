import sqlite3
from pathlib import Path


DB_FILE = Path(__file__).resolve().with_name("store.db")
MAX_RESULT_ROWS = 20


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(f"{DB_FILE.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def get_database_schema() -> dict:
    """Return table columns and foreign-key relationships without reading records."""
    connection = connect()
    try:
        tables = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
        schema = []

        for table in tables:
            table_name = table["name"]
            quoted_name = table_name.replace('"', '""')
            columns = connection.execute(
                f'PRAGMA table_info("{quoted_name}")'
            ).fetchall()
            foreign_keys = connection.execute(
                f'PRAGMA foreign_key_list("{quoted_name}")'
            ).fetchall()
            schema.append(
                {
                    "table": table_name,
                    "columns": [
                        {
                            "name": column["name"],
                            "type": column["type"],
                            "nullable": not bool(column["notnull"]),
                            "primary_key": bool(column["pk"]),
                        }
                        for column in columns
                    ],
                    "foreign_keys": [
                        {
                            "column": foreign_key["from"],
                            "references_table": foreign_key["table"],
                            "references_column": foreign_key["to"],
                        }
                        for foreign_key in foreign_keys
                    ],
                }
            )

        return {"tables": schema}
    finally:
        connection.close()


def run_query(query: str) -> dict:
    """Execute one read-only SELECT query and return at most 20 rows."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty SQL SELECT statement.")

    query = query.strip()
    first_keyword = query.split(None, 1)[0].upper()
    if first_keyword not in {"SELECT", "WITH"}:
        raise ValueError("Only read-only SELECT queries are allowed.")

    connection = connect()
    try:
        cursor = connection.execute(query)
        columns = [column[0] for column in cursor.description or ()]
        rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
        truncated = len(rows) > MAX_RESULT_ROWS

        return {
            "columns": columns,
            "rows": [
                [
                    value.hex() if isinstance(value, bytes) else value
                    for value in row
                ]
                for row in rows[:MAX_RESULT_ROWS]
            ],
            "truncated": truncated,
        }
    finally:
        connection.close()


TOOLS = [
    {
        "function_declarations": [
            {
                "name": "get_database_schema",
                "description": (
                    "Inspect the SQLite database structure. Returns table names, "
                    "columns, data types, primary keys, and foreign-key relationships. "
                    "Call this before writing a query when the schema is not yet known. "
                    "Does not return customer or other table records."
                ),
            },
            {
                "name": "run_query",
                "description": (
                    "Run one read-only SQL SELECT query against the SQLite database. "
                    "Use real table and column names from get_database_schema. "
                    "The database rejects writes, and results are limited to 20 rows. "
                    "Use aggregate queries such as COUNT(*) when a total is requested."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "query": {
                            "type": "STRING",
                            "description": (
                                "A single SQLite SELECT statement. Use only tables "
                                "and columns listed by get_database_schema. Do not "
                                "include markdown fences or multiple statements."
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
