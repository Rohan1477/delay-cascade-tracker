import pytest

from pipeline import config
from pipeline.errors import PipelineError
from pipeline.timezones import add_times, load_timezones

ZONES = load_timezones()


def convert(day, origin, dep, dest, arr, dep_delay=0, arr_delay=0, dep_time=None, arr_time=None):
    """Convert one flight. Returns it with its times as text, and the number of clock mismatches."""
    flight = {
        "flight_date": day, "origin": origin, "dest": dest,
        "crs_dep_time": dep, "dep_time": dep_time or dep, "dep_delay": dep_delay,
        "crs_arr_time": arr, "arr_time": arr_time or arr, "arr_delay": arr_delay,
        "crs_elapsed_min": None, "elapsed_min": None,
    }
    mismatches = add_times([flight], ZONES)["clock_mismatches"]
    text = {name: value.isoformat(timespec="minutes") for name, value in flight.items()
            if name.endswith(("_utc", "_local"))}
    return text, mismatches


def test_same_day_flight():
    times, mismatches = convert("2026-09-03", "ATL", "0800", "MSP", "0940", 10, -5, "0810", "0935")
    assert times["crs_dep_utc"] == "2026-09-03T12:00+00:00"
    assert times["dep_utc"] == "2026-09-03T12:10+00:00"
    assert times["crs_arr_utc"] == "2026-09-03T14:40+00:00"
    assert times["arr_local"] == "2026-09-03T09:35-05:00"
    assert mismatches == 0


def test_arrival_after_midnight_is_the_next_day():
    times, _ = convert("2026-09-03", "LGA", "2230", "DTW", "0025")
    assert times["crs_arr_local"] == "2026-09-04T00:25-04:00"


def test_2400_is_midnight_at_the_end_of_the_day():
    times, mismatches = convert("2026-09-03", "ATL", "2230", "MCO", "2400")
    assert times["crs_arr_local"] == "2026-09-04T00:00-04:00"
    assert mismatches == 0  # 2400 in the file and 00:00 here are the same clock time


def test_delay_that_crosses_midnight():
    times, mismatches = convert("2026-09-03", "ATL", "2350", "MCO", "0110", 30, 30, "0020", "0140")
    assert times["dep_local"] == "2026-09-04T00:20-04:00"
    assert mismatches == 0


def test_westbound_flight_that_lands_at_an_earlier_clock_time():
    # 55 minutes in the air, but Birmingham is an hour behind Atlanta.
    times, _ = convert("2026-09-03", "ATL", "1000", "BHM", "0955")
    assert times["crs_dep_utc"] == "2026-09-03T14:00+00:00"
    assert times["crs_arr_utc"] == "2026-09-03T14:55+00:00"


def test_hawaii_overnight():
    times, _ = convert("2026-09-03", "HNL", "2130", "LAX", "0545")
    assert times["crs_dep_utc"] == "2026-09-04T07:30+00:00"
    assert times["crs_arr_utc"] == "2026-09-04T12:45+00:00"


def test_overnight_flight_when_the_clocks_go_back():
    # Leaves on daylight time, lands on standard time: 4 h 55 min, not 3 h 55 min.
    times, _ = convert("2026-10-31", "LAX", "2300", "ATL", "0555")
    assert times["crs_dep_utc"] == "2026-11-01T06:00+00:00"
    assert times["crs_arr_utc"] == "2026-11-01T10:55+00:00"


def test_delay_across_the_moment_the_clocks_go_forward():
    # Due out at 01:30, an hour late. Clocks jump from 02:00 to 03:00, so it leaves at 03:30.
    times, mismatches = convert("2026-03-08", "ATL", "0130", "MCO", "0400", 60, 0, "0330")
    assert times["dep_local"] == "2026-03-08T03:30-04:00"
    assert mismatches == 0


def test_a_clock_time_that_disagrees_with_the_delay_is_counted():
    _, mismatches = convert("2026-09-03", "ATL", "0800", "MCO", "0930", dep_delay=10,
                            dep_time="0800")
    assert mismatches == 1


def test_unknown_airport_is_named():
    with pytest.raises(PipelineError, match="ZZZ"):
        convert("2026-09-03", "ATL", "0800", "ZZZ", "0930")


def test_table_has_every_hub_and_both_codes_for_west_palm_beach():
    assert set(config.HUBS) <= ZONES.keys()
    assert ZONES["PBI"] == ZONES["DJT"]


def test_a_wrong_time_zone_is_caught_by_elapsed_time_only():
    flight = {
        "flight_date": "2026-09-03", "origin": "ATL", "dest": "CVG",
        "crs_dep_time": "0800", "dep_time": "0810", "dep_delay": 10,
        "crs_arr_time": "0925", "arr_time": "0930", "arr_delay": 5,
        "crs_elapsed_min": 85, "elapsed_min": 80,
    }
    assert add_times([dict(flight)], ZONES) == {"clock_mismatches": 0, "elapsed_mismatches": 0}
    wrong = {**ZONES, "CVG": ZONES["ORD"]}
    assert add_times([dict(flight)], wrong) == {"clock_mismatches": 0, "elapsed_mismatches": 1}
