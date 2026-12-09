import pytest

from gensql.database import SQLValidationError, validate_sql


def test_adds_a_limit():
    checked = validate_sql("SELECT Name FROM Artist", max_rows=7)
    assert checked.sql.endswith("LIMIT 7")


def test_clamps_existing_limit():
    assert "LIMIT 7" in validate_sql("SELECT Name FROM Artist LIMIT 999", max_rows=7).sql


@pytest.mark.parametrize("sql", [
    "SELECT * FROM Artist",
    "SELECT Artist.* FROM Artist",
    "DELETE FROM Artist",
    "SELECT Name FROM Artist; DELETE FROM Artist",
    "PRAGMA table_info(Artist)",
])
def test_rejects_unsafe_queries(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


def test_schema_catalog_uses_explicit_metadata_columns(tmp_path):
    from gensql.database import SQLiteReadOnlyDB
    import sqlite3

    database = tmp_path / "example.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE Example (ExampleId INTEGER PRIMARY KEY, Name TEXT)")
    catalog = SQLiteReadOnlyDB(database).schema_catalog()
    assert "TABLE Example" in catalog
    assert "ExampleId" in catalog
    assert "columns:" in catalog
    assert "ON" not in catalog
