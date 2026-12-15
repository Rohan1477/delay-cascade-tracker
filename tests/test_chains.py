from datetime import datetime, timedelta, timezone

from pipeline.chains import build_chains

MIDNIGHT = datetime(2026, 9, 3, tzinfo=timezone.utc)


def leg(origin, dest, dep_min, arr_min, dep_delay=0, arr_delay=0, tail="N1", day="2026-09-03"):
    """A flight scheduled dep_min and arr_min minutes after midnight UTC."""
    crs_dep = MIDNIGHT + timedelta(minutes=dep_min)
    crs_arr = MIDNIGHT + timedelta(minutes=arr_min)
    return {
        "flight_date": day, "tail": tail, "flight_number": "1", "origin": origin, "dest": dest,
        "crs_dep_utc": crs_dep, "dep_utc": crs_dep + timedelta(minutes=dep_delay),
        "crs_arr_utc": crs_arr, "arr_utc": crs_arr + timedelta(minutes=arr_delay),
        "dep_delay": dep_delay, "arr_delay": arr_delay,
    }


def pair_with_ground_time(minutes):
    """ATL-MCO-ATL with this much scheduled time on the ground in Orlando."""
    return build_chains([leg("ATL", "MCO", 600, 700), leg("MCO", "ATL", 700 + minutes, 900 + minutes)])


def test_unbroken_chain():
    flights, turns = build_chains([
        leg("ATL", "MCO", 600, 700, arr_delay=40),
        leg("MCO", "ATL", 750, 850, dep_delay=35, arr_delay=30),
        leg("ATL", "LGA", 920, 1050, dep_delay=20),
    ])
    assert [f["day_seq"] for f in flights] == [1, 2, 3]
    assert {f["chain_id"] for f in flights} == {1}
    assert {f["break_before"] for f in flights} == {None}
    assert turns[0] == {
        "prev_flight_id": 1, "next_flight_id": 2, "airport": "MCO", "incoming_arr_delay": 40,
        "sched_ground_min": 50, "next_dep_delay": 35, "absorbed_min": 5, "excluded_reason": None,
    }
    assert len(turns) == 2


def test_airport_mismatch_breaks_the_chain():
    flights, turns = build_chains([leg("ATL", "JFK", 600, 700), leg("LGA", "ATL", 760, 900)])
    assert [f["chain_id"] for f in flights] == [1, 2]
    assert [f["day_seq"] for f in flights] == [1, 2]  # position in the day carries on
    assert flights[1]["break_before"] == "airport_mismatch"
    assert turns == []


def test_airport_mismatch_is_the_reason_even_after_a_long_gap():
    flights, _ = build_chains([leg("ATL", "JFK", 100, 200), leg("LGA", "ATL", 900, 1000)])
    assert flights[1]["break_before"] == "airport_mismatch"


def test_ground_time_of_240_holds_and_241_breaks():
    flights, turns = pair_with_ground_time(240)
    assert flights[1]["break_before"] is None
    assert turns[0]["sched_ground_min"] == 240
    flights, turns = pair_with_ground_time(241)
    assert flights[1]["break_before"] == "long_ground"
    assert turns == []


def test_ground_time_of_20_counts_and_19_is_excluded():
    _, [turn] = pair_with_ground_time(20)
    assert turn["excluded_reason"] is None
    _, [turn] = pair_with_ground_time(19)
    assert turn["excluded_reason"] == "short_ground"


def test_negative_ground_time_is_kept_but_excluded():
    _, [turn] = pair_with_ground_time(-30)
    assert (turn["sched_ground_min"], turn["excluded_reason"]) == (-30, "short_ground")


def test_legs_are_ordered_by_actual_departure():
    # The ATL-MCO leg was due out first but left three hours late, after the other one.
    flights, _ = build_chains([
        leg("ATL", "MCO", 600, 700, dep_delay=180, arr_delay=180),
        leg("LGA", "ATL", 610, 740),
    ])
    assert [f["origin"] for f in flights] == ["LGA", "ATL"]


def test_each_aircraft_and_day_starts_again():
    flights, turns = build_chains([
        leg("ATL", "MCO", 600, 700),
        leg("MCO", "ATL", 750, 850, tail="N2"),
        leg("MCO", "ATL", 2190, 2290, day="2026-09-04"),
    ])
    assert [f["day_seq"] for f in flights] == [1, 1, 1]
    assert [f["chain_id"] for f in flights] == [1, 2, 3]
    assert {f["break_before"] for f in flights} == {None}
    assert turns == []


def test_flights_filed_under_the_next_date_break_the_chain():
    # N915AT in April 2024: the last leg of one day left after two flights of the next day.
    flights, turns = build_chains([
        leg("CVG", "ATL", 600, 700),
        leg("ATL", "ATW", 790, 900, dep_delay=900, arr_delay=900),
        leg("ATL", "BHM", 1400, 1450, day="2026-09-04"),
        leg("BHM", "ATL", 1500, 1560, day="2026-09-04"),
    ])
    assert [f["break_before"] for f in flights] == [None, "other_date", None, None]
    assert [(t["prev_flight_id"], t["next_flight_id"]) for t in turns] == [(3, 4)]
