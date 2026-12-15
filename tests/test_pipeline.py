"""Run the whole pipeline on the fixture's flights, written out as a BTS file.

The expected answers come from tests/fixture_db.py, which was worked out by hand.
"""

import io
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta

import pytest

from pipeline import config, download
from pipeline.__main__ import main
from pipeline.errors import PipelineError
from tests.fixture_db import EXAMPLES, FLIGHTS

COLUMNS = [
    "Year", "FlightDate", "Reporting_Airline", "Tail_Number", "Flight_Number_Reporting_Airline",
    "Origin", "OriginCityName", "Dest", "CRSDepTime", "DepTime", "DepDelay", "CRSArrTime",
    "ArrTime", "ArrDelay", "Cancelled", "Diverted", "CarrierDelay", "WeatherDelay", "NASDelay",
    "SecurityDelay", "LateAircraftDelay", "CRSElapsedTime", "ActualElapsedTime",
]
CAUSES = COLUMNS[-7:-2]


def clock(scheduled, delay=0):
    return (datetime.fromisoformat(scheduled) + timedelta(minutes=delay)).strftime("%H%M")


def minutes_between(start, end):
    gap = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    return round(gap.total_seconds() / 60)


def bts_row(flight):
    (_, day, tail, number, origin, dest, _, _, _, crs_dep, crs_arr, dep_delay, arr_delay,
     causes) = flight
    row = {
        "Year": day[:4], "FlightDate": day, "Reporting_Airline": "DL", "Tail_Number": tail,
        "Flight_Number_Reporting_Airline": number, "Origin": origin,
        "OriginCityName": "Somewhere, US", "Dest": dest,
        "CRSDepTime": clock(crs_dep), "DepTime": clock(crs_dep, dep_delay),
        "DepDelay": f"{dep_delay}.00", "CRSArrTime": clock(crs_arr),
        "ArrTime": clock(crs_arr, arr_delay), "ArrDelay": f"{arr_delay}.00",
        "Cancelled": "0.00", "Diverted": "0.00",
        "CRSElapsedTime": f"{minutes_between(crs_dep, crs_arr)}.00",
        "ActualElapsedTime": f"{minutes_between(crs_dep, crs_arr) + arr_delay - dep_delay}.00",
    }
    for name, minutes in zip(CAUSES, causes or [""] * 5):
        row[name] = f"{minutes}.00" if causes else ""
    return row


def all_rows():
    rows = [bts_row(flight) for flight in FLIGHTS]
    flown = rows[0]
    nothing_flown = {"DepTime": "", "DepDelay": "", "ArrTime": "", "ArrDelay": ""}
    return [
        {**flown, **nothing_flown, "Cancelled": "1.00"},
        {**flown, **nothing_flown, "Cancelled": "1.00", "Tail_Number": ""},
        {**flown, "ArrTime": "", "ArrDelay": "", "Diverted": "1.00"},
        {**flown, "Tail_Number": ""},
        {**flown, "Reporting_Airline": "AA"},
        {**flown, "Reporting_Airline": "9E"},
        *reversed(rows),  # the real file is not in flying order either
    ]


def write_zip(path, rows):
    lines = [",".join(f'"{name}"' for name in COLUMNS) + ","]
    lines += [",".join(f'"{row[name]}"' for name in COLUMNS) + "," for row in rows]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("On_Time.csv", "\n".join(lines) + "\n")
        archive.writestr("readme.html", "<html></html>")


@pytest.fixture(scope="module")
def pipeline_con(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pipeline")
    write_zip(folder / "bts.zip", all_rows())
    assert main(["--zip", str(folder / "bts.zip"), "--db", str(folder / "out.db")]) == 0
    con = sqlite3.connect(folder / "out.db")
    con.row_factory = sqlite3.Row
    yield con
    con.close()


@pytest.mark.parametrize("table, key", [
    ("flights", "flight_id"), ("turns", "next_flight_id"), ("cascades", "cascade_id")])
def test_table_matches_the_hand_worked_answers(pipeline_con, fixture_con, table, key):
    sql = f"SELECT * FROM {table} ORDER BY {key}"
    ours = [dict(row) for row in pipeline_con.execute(sql)]
    by_hand = [dict(row) for row in fixture_con.execute(sql)]
    assert len(by_hand) > 0
    assert ours == by_hand


def test_summary_matches_the_hand_worked_answers(pipeline_con):
    ours = {key: json.loads(value) for key, value in
            pipeline_con.execute("SELECT key, value FROM summary")}
    by_hand = json.loads((EXAMPLES / "summary.json").read_text())
    assert ours.keys() == by_hand.keys()
    for key in by_hand.keys() - {"model"}:
        assert ours[key] == by_hand[key], key
    assert ours["model"] is None  # 14 flights are far too few to fit


def test_a_failed_run_prints_a_message_and_keeps_the_old_database(tmp_path, capsys):
    (tmp_path / "bts.zip").write_text("not a zip")
    (tmp_path / "out.db").write_text("the old database")
    assert main(["--zip", str(tmp_path / "bts.zip"), "--db", str(tmp_path / "out.db")]) == 1
    assert "Could not read" in capsys.readouterr().err
    assert (tmp_path / "out.db").read_text() == "the old database"


# --- Finding the file. None of these use the network. ---

BTS = config.BTS_URL.format(year=config.YEAR, month=config.MONTH)
ARCHIVE = config.ARCHIVE_URL.format(year=config.YEAR, month=config.MONTH)


@pytest.fixture
def web(tmp_path, monkeypatch):
    """A pretend web. Set `pages` to the links that work; `asked` records every link tried."""
    class Web:
        raw_dir = tmp_path / "raw"
        pages = {}
        asked = []

    def urlopen(url, timeout):
        Web.asked.append(url)
        if url not in Web.pages:
            raise ConnectionResetError("Connection reset by peer")
        return io.BytesIO(Web.pages[url])

    monkeypatch.setattr(config, "RAW_DIR", Web.raw_dir)
    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    return Web


def zip_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("flights.csv", "data")
    return buffer.getvalue()


def test_local_file_is_used_first(web, capsys):
    web.raw_dir.mkdir()
    local = web.raw_dir / config.BTS_FILENAME.format(year=config.YEAR, month=config.MONTH)
    local.write_bytes(zip_bytes())
    assert download.get_zip() == local
    assert web.asked == []
    assert "local file" in capsys.readouterr().out


def test_bts_is_tried_before_the_archive(web, capsys):
    web.pages = {BTS: zip_bytes(), ARCHIVE: zip_bytes()}
    assert download.get_zip().read_bytes() == zip_bytes()
    assert web.asked == [BTS]
    assert f"Downloaded from {BTS}" in capsys.readouterr().out


def test_archive_is_used_when_bts_is_down(web, capsys):
    web.pages = {ARCHIVE: zip_bytes()}
    assert download.get_zip().exists()
    assert web.asked == [BTS, ARCHIVE]
    assert f"Downloaded from {ARCHIVE}" in capsys.readouterr().out


def test_both_sources_failing_gives_both_links_and_the_folder(web):
    web.pages = {ARCHIVE: b"<html>Not a zip</html>"}
    with pytest.raises(PipelineError) as error:
        download.get_zip()
    for expected in (BTS, "reset by peer", ARCHIVE, "not a complete zip", str(web.raw_dir)):
        assert expected in str(error.value)
    assert list(web.raw_dir.iterdir()) == []  # no partial file left behind
