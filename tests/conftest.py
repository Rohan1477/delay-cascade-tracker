import sqlite3

import pytest

from tests import fixture_db


@pytest.fixture(scope="session")
def fixture_db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "fixture.db"
    fixture_db.build(path)
    return path


@pytest.fixture
def fixture_con(fixture_db_path):
    con = sqlite3.connect(fixture_db_path)
    con.row_factory = sqlite3.Row
    yield con
    con.close()
