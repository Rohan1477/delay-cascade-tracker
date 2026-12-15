"""Check the README's numbers against the real database. Skipped if it has not been built."""

import json
import sqlite3

import pytest

from pipeline import config

README = (config.ROOT_DIR / "README.md").read_text()
TEXT = " ".join(README.split())  # so a sentence can wrap across lines


@pytest.fixture(scope="module")
def con():
    if not config.DB_PATH.exists():
        pytest.skip("data/cascades.db has not been built")
    con = sqlite3.connect(config.DB_PATH)
    yield con
    con.close()


@pytest.fixture(scope="module")
def summary(con):
    return {key: json.loads(value) for key, value in con.execute("SELECT * FROM summary")}


def test_counts(con, summary):
    counts = summary["row_counts"]
    aircraft, aircraft_days = con.execute(
        "SELECT COUNT(DISTINCT tail), COUNT(DISTINCT tail || flight_date) FROM flights").fetchone()
    assert f"{counts['kept']:,} flights by {aircraft} aircraft" in TEXT
    assert f"All {counts['kept']:,} results match" in TEXT and counts["clock_mismatches"] == 0
    assert (f"Drop {counts['dropped_cancelled']} cancelled and "
            f"{counts['dropped_diverted']} diverted") in TEXT
    assert "No remaining row lacked a tail number" in TEXT and counts["dropped_no_tail"] == 0
    assert f"{counts['turns_excluded_short_ground']} pairs of legs" in TEXT
    days_with = con.execute("SELECT COUNT(DISTINCT tail || flight_date) FROM cascades").fetchone()[0]
    assert (f"There were {counts['cascades']:,} in the month, "
            f"on {days_with / aircraft_days:.0%} of aircraft-days") in TEXT


def test_cascade_shares(con):
    late = con.execute("SELECT COUNT(*) FROM flights WHERE dep_delay >= 15").fetchone()[0]
    cascades, roots_late, roots_on_time, downstream = con.execute(
        """SELECT COUNT(*), SUM(r.dep_delay >= 15), SUM(r.dep_delay < 15), SUM(c.downstream_legs)
           FROM cascades c JOIN flights r ON r.flight_id = c.root_flight_id""").fetchone()
    assert f"legs account for {(roots_late + downstream) / late:.0%} of all departures" in TEXT
    assert f"In {roots_on_time / cascades:.0%} of cascades the first leg left on time" in TEXT
    swaps = con.execute(
        """SELECT COUNT(DISTINCT c.cascade_id) FROM cascades c
           JOIN turns t ON t.next_flight_id > c.root_flight_id AND t.next_flight_id <= c.last_flight_id
           WHERE t.excluded_reason IS NOT NULL""").fetchone()[0]
    assert "a cascade ends there" in TEXT and swaps == 0


def test_absorption(con, summary):
    share, incoming, absorbed = con.execute(
        """SELECT AVG(absorbed_min > 0), AVG(incoming_arr_delay), AVG(absorbed_min) FROM turns
           WHERE excluded_reason IS NULL AND incoming_arr_delay >= 15""").fetchone()
    assert f"less late {share:.0%} of the time" in TEXT
    assert f"average late arrival was {incoming:.0f} minutes" in TEXT
    assert f"average amount absorbed was {absorbed:.0f}" in TEXT
    by_airport = {row["airport"]: row["mean_absorbed"] for row in summary["absorption_by_hub"]}
    names = sorted(by_airport.keys() - {"Other"}, key=by_airport.get, reverse=True) + ["Other"]
    assert "| " + " | ".join(names).replace("Other", "All others") + " |" in README
    assert "| " + " | ".join(str(by_airport[name]) for name in names) + " |" in README


def test_model(summary):
    model, headline = summary["model"], summary["model"]["headline"]
    errors = model["test_mae_min"]
    assert f"associated with {headline['absorbed_per_10_min_ground']:.1f} more minutes" in TEXT
    assert (f"95% interval {headline['interval_low']:.1f} to "
            f"{headline['interval_high']:.1f}") in TEXT
    assert f"covers {headline['share_of_late_turns']:.0%} of late arrivals" in TEXT
    assert f"| The model | {errors['model']:.1f} min |" in README
    assert f"equals the incoming delay | {errors['same_as_incoming']:.1f} min |" in README
    assert f"the average delay | {errors['average_delay']:.1f} min |" in README
