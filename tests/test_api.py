"""Check the API against the example responses, using the fixture database."""

import json
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from api.lambda_handler import handler
from api.main import app
from tests.fixture_db import EXAMPLES


def example(name):
    return json.loads((EXAMPLES / name).read_text())


@pytest.fixture
def client(fixture_db_path, monkeypatch):
    monkeypatch.setenv("CASCADES_DB", str(fixture_db_path))
    return TestClient(app)


@pytest.fixture
def editable_db(fixture_db_path, tmp_path, monkeypatch):
    """A connection to a private copy of the fixture database, which the API then reads."""
    path = tmp_path / "copy of fixture #1.db"  # characters that need escaping in a URI
    shutil.copy(fixture_db_path, path)
    monkeypatch.setenv("CASCADES_DB", str(path))
    con = sqlite3.connect(path)
    yield con
    con.close()


# --- Whole responses match the examples -------------------------------------

@pytest.mark.parametrize("url, name", [
    ("/health", "health.json"),
    ("/cascades?date=2026-09-03", "cascades.json"),
    ("/chain?tail=N303DL&date=2026-09-03", "chain_n303dl.json"),
    ("/summary", "summary.json"),
])
def test_response_matches_example(client, url, name):
    response = client.get(url)
    assert response.status_code == 200
    assert response.json() == example(name)


def test_chain_lists_the_cascades_of_that_day(client):
    body = client.get("/chain?tail=N202DL&date=2026-09-03").json()
    assert body["cascades"] == example("chain_n202dl_cascades.json")


# --- Behaviour the examples do not show -------------------------------------

def test_day_without_cascades(client):
    response = client.get("/cascades?date=2026-09-04")
    assert response.status_code == 200
    assert response.json() == {"date": "2026-09-04", "total": 0, "cascades": []}


def test_top_ten_with_ties_broken_by_tail(client, editable_db):
    # Ten more cascades make 12. The first two added tie, with the higher tail added first.
    extra = [("N303DL", 11, 13, 500), ("N101DL", 1, 3, 500)]
    extra += [("N101DL", 1, 3, minutes) for minutes in range(200, 208)]
    editable_db.executemany(
        """INSERT INTO cascades (flight_date, tail, root_flight_id, last_flight_id,
                                 downstream_legs, downstream_delay_min)
           VALUES ('2026-09-03', ?, ?, ?, 2, ?)""", extra)
    editable_db.commit()
    body = client.get("/cascades?date=2026-09-03").json()
    assert body["total"] == 12
    assert [c["rank"] for c in body["cascades"]] == list(range(1, 11))
    assert [c["tail"] for c in body["cascades"][:2]] == ["N101DL", "N303DL"]
    minutes = [c["downstream_delay_min"] for c in body["cascades"]]
    assert minutes == [500, 500, 207, 206, 205, 204, 203, 202, 201, 200]


def test_tail_ignores_case_and_outer_spaces(client):
    response = client.get("/chain", params={"tail": " n303dl ", "date": "2026-09-03"})
    assert response.json() == example("chain_n303dl.json")


def test_model_may_be_null(client, editable_db):
    editable_db.execute("UPDATE summary SET value = 'null' WHERE key = 'model'")
    editable_db.commit()
    response = client.get("/summary")
    assert response.status_code == 200
    assert response.json() == {**example("summary.json"), "model": None}


def test_home_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Delay Cascade Tracker" in response.text


# --- Errors -----------------------------------------------------------------

BAD_DATE = "The date must be a real date written as YYYY-MM-DD."
COVERS = "The data covers 2026-09-03 to 2026-09-04."


@pytest.mark.parametrize("url, status, detail", [
    ("/cascades", 422, "Missing required parameter: date."),
    ("/chain", 422, "Missing required parameter: tail, date."),
    ("/chain?date=2026-09-03", 422, "Missing required parameter: tail."),
    ("/chain?tail=N303DL", 422, "Missing required parameter: date."),
    ("/chain?tail=%20&date=2026-09-03", 422, "The tail number must not be empty."),
    ("/cascades?date=", 422, BAD_DATE),
    ("/cascades?date=yesterday", 422, BAD_DATE),
    ("/cascades?date=2026-9-3", 422, BAD_DATE),
    ("/cascades?date=20260903", 422, BAD_DATE),
    ("/cascades?date=2026-09-31", 422, BAD_DATE),
    ("/chain?tail=N303DL&date=03/09/2026", 422, BAD_DATE),
    ("/cascades?date=2026-09-02", 404, f"No data for 2026-09-02. {COVERS}"),
    ("/cascades?date=2026-09-05", 404, f"No data for 2026-09-05. {COVERS}"),
    ("/chain?tail=N303DL&date=2025-09-03", 404, f"No data for 2025-09-03. {COVERS}"),
    ("/chain?tail=N999DL&date=2026-09-03", 404, "No flights for that tail number on 2026-09-03."),
    ("/chain?tail=N303DL&date=2026-09-04", 404, "No flights for that tail number on 2026-09-04."),
    ("/no-such-page", 404, "Not Found"),
])
def test_errors_are_one_plain_sentence(client, url, status, detail):
    response = client.get(url)
    assert response.status_code == status
    assert response.json() == {"detail": detail}


@pytest.mark.parametrize("tail", ["' OR '1'='1", "N303DL'; DROP TABLE flights; --"])
def test_sql_in_tail_is_treated_as_text(client, tail):
    response = client.get("/chain", params={"tail": tail, "date": "2026-09-03"})
    assert response.status_code == 404
    assert client.get("/chain?tail=N303DL&date=2026-09-03").json() == example("chain_n303dl.json")


@pytest.mark.parametrize("url", [
    "/health", "/summary", "/cascades?date=2026-09-03", "/chain?tail=N303DL&date=2026-09-03",
])
@pytest.mark.parametrize("content", [None, "this is not a database"])
def test_missing_or_broken_database_gives_503(tmp_path, monkeypatch, url, content):
    path = tmp_path / "bad.db"
    if content:
        path.write_text(content)
    monkeypatch.setenv("CASCADES_DB", str(path))
    response = TestClient(app).get(url)
    assert response.status_code == 503
    assert response.json() == {"detail": "The database cannot be read."}
    assert path.exists() == bool(content)  # opening read-only must not create a file


def test_unexpected_error_is_still_json(client, editable_db):
    editable_db.execute("UPDATE summary SET value = 'not json' WHERE key = 'model'")
    editable_db.commit()
    response = TestClient(app, raise_server_exceptions=False).get("/summary")
    assert response.status_code == 500
    assert response.json() == {"detail": "Something went wrong on the server."}


# --- Lambda -----------------------------------------------------------------

def test_lambda_handler_answers_a_function_url_event(client):
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/chain",
        "rawQueryString": "tail=n303dl&date=2026-09-03",
        "headers": {"host": "example.lambda-url.us-east-1.on.aws"},
        "requestContext": {
            "http": {"method": "GET", "path": "/chain", "protocol": "HTTP/1.1",
                     "sourceIp": "127.0.0.1", "userAgent": "test"},
        },
        "isBase64Encoded": False,
    }
    response = handler(event, None)
    assert response["statusCode"] == 200
    assert response["headers"]["content-type"] == "application/json"
    assert json.loads(response["body"]) == example("chain_n303dl.json")
