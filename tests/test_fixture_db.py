"""Check the hand-made fixture against itself, so later tests can trust it."""

import json
from datetime import datetime

from pipeline import config
from tests.fixture_db import EXAMPLES


def _instant(text):
    return datetime.fromisoformat(text)


def test_utc_and_local_columns_name_the_same_instant(fixture_con):
    for row in fixture_con.execute("SELECT * FROM flights"):
        for name in ("crs_dep", "dep", "crs_arr", "arr"):
            assert _instant(row[name + "_utc"]) == _instant(row[name + "_local"])


def test_known_utc_times(fixture_con):
    sea = fixture_con.execute("SELECT * FROM flights WHERE flight_number='2001'").fetchone()
    assert (sea["crs_dep_utc"], sea["crs_arr_utc"]) == ("2026-09-03T14:00Z", "2026-09-03T17:20Z")
    late = fixture_con.execute("SELECT * FROM flights WHERE flight_number='2005'").fetchone()
    assert (late["crs_dep_utc"], late["arr_utc"]) == ("2026-09-04T02:30Z", "2026-09-04T05:00Z")


def test_turns_agree_with_the_flights_they_join(fixture_con):
    rows = fixture_con.execute(
        """SELECT t.*, p.chain_id AS pc, n.chain_id AS nc, p.dest, n.origin, p.arr_delay,
                  n.dep_delay, p.crs_arr_utc, n.crs_dep_utc
           FROM turns t JOIN flights p ON p.flight_id = t.prev_flight_id
                        JOIN flights n ON n.flight_id = t.next_flight_id"""
    ).fetchall()
    assert len(rows) == 8
    for r in rows:
        assert r["pc"] == r["nc"]
        assert r["airport"] == r["dest"] == r["origin"]
        ground = _instant(r["crs_dep_utc"]) - _instant(r["crs_arr_utc"])
        assert r["sched_ground_min"] == ground.total_seconds() / 60
        assert r["absorbed_min"] == r["arr_delay"] - r["dep_delay"]
        assert (r["excluded_reason"] is not None) == (r["sched_ground_min"] < config.MIN_GROUND_MIN)


def test_cascade_totals_are_the_sum_of_their_downstream_legs(fixture_con):
    for c in fixture_con.execute("SELECT * FROM cascades").fetchall():
        legs = fixture_con.execute(
            "SELECT dep_delay FROM flights WHERE flight_id > ? AND flight_id <= ?",
            (c["root_flight_id"], c["last_flight_id"]),
        ).fetchall()
        assert len(legs) == c["downstream_legs"]
        assert sum(leg[0] for leg in legs) == c["downstream_delay_min"]


def test_summary_counts_match_the_tables(fixture_con):
    counts = json.loads((EXAMPLES / "summary.json").read_text())["row_counts"]
    one = lambda sql: fixture_con.execute(sql).fetchone()[0]
    assert counts["kept"] == one("SELECT COUNT(*) FROM flights")
    assert counts["chains"] == one("SELECT COUNT(DISTINCT chain_id) FROM flights")
    assert counts["turns"] == one("SELECT COUNT(*) FROM turns")
    assert counts["cascades"] == one("SELECT COUNT(*) FROM cascades")
    dropped = sum(v for k, v in counts.items() if k.startswith("dropped_"))
    assert counts["carrier_rows"] == counts["kept"] + dropped
