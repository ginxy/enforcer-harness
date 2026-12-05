import pytest
from app.core.testing import Client


@pytest.fixture
def client(tmp_path):
    instance = Client(tmp_path / "test.sqlite3")
    yield instance
    instance.close()
