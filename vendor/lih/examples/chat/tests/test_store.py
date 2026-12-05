import importlib.util
import sqlite3
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "candidate_store", Path(__file__).parents[1] / "python/server.py"
)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "test.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE chats (id TEXT PRIMARY KEY, owner TEXT, messages TEXT)")
        connection.execute("INSERT INTO chats VALUES ('one', 'alice', '[\"Private message\"]')")
    return path


def test_owner_can_read(database):
    assert store.read_messages(database, "one", "alice") == (200, {"messages": ["Private message"]})


def test_foreign_owner_is_hidden(database):
    assert store.read_messages(database, "one", "bob") == (404, store.NOT_FOUND)


def test_missing_chat_is_hidden(database):
    assert store.read_messages(database, "missing", "alice") == (404, store.NOT_FOUND)
