import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from querypilot.db import Database


@pytest.fixture
def sqlite_database(tmp_path):
    path = tmp_path / "read-only-test.db"
    url = URL.create("sqlite+pysqlite", database=str(path))
    setup_engine = create_engine(url)
    with setup_engine.begin() as connection:
        connection.execute(text("CREATE TABLE records (id INTEGER PRIMARY KEY)"))
        connection.execute(
            text("INSERT INTO records (id) VALUES " + ",".join(f"({i})" for i in range(30)))
        )
    setup_engine.dispose()
    database = Database(url)
    try:
        yield database, url
    finally:
        database.close()


def _record_count(url):
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return connection.scalar(text("SELECT COUNT(*) FROM records"))
    finally:
        engine.dispose()


def test_select_results_are_limited_to_twenty_rows(sqlite_database):
    database, _path = sqlite_database

    result = database.run_query("SELECT id FROM records ORDER BY id")

    assert len(result["rows"]) == 20
    assert result["truncated"] is True


def test_read_only_common_table_expression_is_allowed(sqlite_database):
    database, _url = sqlite_database

    result = database.run_query(
        "WITH selected AS (SELECT id FROM records WHERE id < 3) "
        "SELECT id FROM selected ORDER BY id"
    )

    assert result["rows"] == [[0], [1], [2]]


def test_read_only_union_query_is_allowed(sqlite_database):
    database, _url = sqlite_database

    result = database.run_query("SELECT 1 AS id UNION SELECT 2")

    assert sorted(row[0] for row in result["rows"]) == [1, 2]


@pytest.mark.parametrize(
    "query",
    [
        "SELECT 1; DELETE FROM records",
        "WITH doomed AS (SELECT id FROM records) DELETE FROM records",
    ],
)
def test_mutating_or_multiple_statements_are_rejected_without_changing_data(
    sqlite_database, query
):
    database, url = sqlite_database

    with pytest.raises(ValueError):
        database.run_query(query)

    assert _record_count(url) == 30


def test_sqlite_query_only_blocks_write_statements(sqlite_database):
    database, url = sqlite_database

    with pytest.raises(ValueError):
        database.run_query("DELETE FROM records")

    assert _record_count(url) == 30
