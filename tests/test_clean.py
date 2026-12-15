import zipfile

import pytest

from pipeline.clean import NEEDED_COLUMNS, load_flights
from pipeline.errors import PipelineError

GOOD = {
    "FlightDate": "2026-09-03", "Reporting_Airline": "DL", "Tail_Number": "N101DL",
    "Flight_Number_Reporting_Airline": "1001", "Origin": "ATL", "Dest": "MCO",
    "CRSDepTime": "0005", "DepTime": "0003", "DepDelay": "-2.00",
    "CRSArrTime": "0130", "ArrTime": "0150", "ArrDelay": "20.00",
    "Cancelled": "0.00", "Diverted": "0.00",
    "CarrierDelay": "20.00", "WeatherDelay": "0.00", "NASDelay": "0.00",
    "SecurityDelay": "0.00", "LateAircraftDelay": "0.00",
    "CRSElapsedTime": "85.00", "ActualElapsedTime": "107.00",
}


def make_zip(tmp_path, rows, columns=NEEDED_COLUMNS):
    """Like the real file: every value quoted, a trailing comma, and a readme beside the CSV."""
    lines = [",".join(f'"{name}"' for name in columns) + ","]
    lines += [",".join(f'"{row[name]}"' for name in columns) + "," for row in rows]
    path = tmp_path / "bts.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("flights.csv", "\n".join(lines))
        archive.writestr("readme.html", "<html></html>")
    return path


def test_a_good_row_becomes_a_flight(tmp_path):
    [flight], _ = load_flights(make_zip(tmp_path, [GOOD]))
    assert flight["tail"] == "N101DL"
    assert flight["crs_dep_time"] == "0005"  # still text, zeros kept
    assert (flight["dep_delay"], flight["arr_delay"]) == (-2, 20)
    assert flight["carrier_delay"] == 20
    assert (flight["crs_elapsed_min"], flight["elapsed_min"]) == (85, 107)


def test_blank_delay_causes_become_none(tmp_path):
    [flight], _ = load_flights(make_zip(tmp_path, [{**GOOD, "CarrierDelay": ""}]))
    assert flight["carrier_delay"] is None


@pytest.mark.parametrize("change, reason", [
    ({"Cancelled": "1.00", "DepTime": "", "DepDelay": ""}, "dropped_cancelled"),
    ({"Diverted": "1.00", "ArrDelay": ""}, "dropped_diverted"),
    ({"Tail_Number": ""}, "dropped_no_tail"),
    ({"Tail_Number": "  "}, "dropped_no_tail"),
    ({"ArrTime": ""}, "dropped_missing_times"),
    ({"DepDelay": ""}, "dropped_missing_times"),
])
def test_each_drop_reason(tmp_path, change, reason):
    flights, counts = load_flights(make_zip(tmp_path, [GOOD, {**GOOD, **change}]))
    assert len(flights) == counts["kept"] == 1
    assert {name: n for name, n in counts.items() if name.startswith("dropped_") and n} == {reason: 1}


def test_counts_add_up_and_each_row_is_counted_once(tmp_path):
    rows = [
        GOOD,
        {**GOOD, "Reporting_Airline": "AA"},
        {**GOOD, "Cancelled": "1.00", "Tail_Number": "", "DepTime": ""},  # three problems
        {**GOOD, "Diverted": "1.00", "Tail_Number": ""},
        {**GOOD, "Tail_Number": "", "ArrTime": ""},
        {**GOOD, "ArrTime": ""},
    ]
    _, counts = load_flights(make_zip(tmp_path, rows))
    assert counts == {
        "file_rows": 6, "carrier_rows": 5, "dropped_cancelled": 1, "dropped_diverted": 1,
        "dropped_no_tail": 1, "dropped_missing_times": 1, "kept": 1,
    }


def test_missing_column_is_named(tmp_path):
    columns = [name for name in NEEDED_COLUMNS if name != "ArrDelay"]
    with pytest.raises(PipelineError, match="ArrDelay"):
        load_flights(make_zip(tmp_path, [GOOD], columns))


def test_a_file_that_is_not_a_zip(tmp_path):
    path = tmp_path / "bts.zip"
    path.write_text("<html>Service unavailable</html>")
    with pytest.raises(PipelineError, match="Could not read"):
        load_flights(path)


def test_no_usable_flights(tmp_path):
    with pytest.raises(PipelineError, match="no usable DL flights"):
        load_flights(make_zip(tmp_path, [{**GOOD, "Reporting_Airline": "AA"}]))
