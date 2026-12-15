from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from pipeline import model

DATES = [f"2026-09-{day:02d}" for day in range(1, 31)]


def made_up_turns(turns_per_day=40, noise=2):
    """Turns where every extra minute on the ground takes exactly 0.2 off the next delay."""
    rng = np.random.default_rng(1)
    count = turns_per_day * len(DATES)
    rows = pd.DataFrame({
        "flight_date": np.repeat(DATES, turns_per_day),
        "airport": rng.choice(["ATL", "DTW", "Other"], count),
        "hour": rng.integers(7, 23, count),
        "incoming_arr_delay": rng.integers(15, 120, count),
        "sched_ground_min": rng.integers(40, 91, count),
    })
    rows["next_dep_delay"] = (10 + 0.8 * rows["incoming_arr_delay"] - 0.2 * rows["sched_ground_min"]
                              + 6 * (rows["airport"] == "ATL") + rng.normal(0, noise, count))
    return rows


def test_recovers_a_known_ground_time_slope():
    result = model.evaluate(made_up_turns(), DATES)
    headline = result["headline"]
    assert headline["absorbed_per_10_min_ground"] == pytest.approx(2.0, abs=0.1)
    # One interval in 20 should miss the true value, so this does not insist that it holds 2.0.
    assert headline["interval_low"] < headline["absorbed_per_10_min_ground"] < headline["interval_high"]
    assert headline["interval_high"] - headline["interval_low"] < 0.3
    assert result["coefficients"]["incoming_arr_delay"] == pytest.approx(0.8, abs=0.02)


def test_last_seven_days_are_the_test_split():
    result = model.evaluate(made_up_turns(), DATES)
    assert result["train_dates"] == ["2026-09-01", "2026-09-23"]
    assert result["test_dates"] == ["2026-09-24", "2026-09-30"]
    assert (result["train_turns"], result["test_turns"]) == (23 * 40, 7 * 40)
    assert sum(b["turns"] for b in result["fit_by_ground_time"]) == 7 * 40


def test_a_baseline_that_beats_the_model_is_still_reported():
    rows = made_up_turns()
    in_test = rows["flight_date"] >= "2026-09-24"
    rows.loc[in_test, "next_dep_delay"] = rows.loc[in_test, "incoming_arr_delay"]
    errors = model.evaluate(rows, DATES)["test_mae_min"]
    assert errors["same_as_incoming"] == 0
    assert errors["model"] > 0


def test_typical_change_guess_takes_off_the_usual_amount():
    rows = made_up_turns()
    rows["next_dep_delay"] = rows["incoming_arr_delay"] - 6
    result = model.evaluate(rows, DATES)
    assert result["typical_absorbed_min"] == 6
    assert result["test_mae_min"]["typical_change"] == 0


def test_interval_allows_for_days_that_differ():
    # Ground time helps on some days and not on others, so 23 days leave a lot of doubt. Drawing
    # single stops would hide that, because every sample would contain a mix of all the days.
    rows = made_up_turns()
    good_day = rows["flight_date"].str[-1].astype(int) % 2 == 0
    rows["next_dep_delay"] -= good_day * 0.5 * (rows["sched_ground_min"] - 65)
    headline = model.evaluate(rows, DATES)["headline"]
    assert headline["interval_high"] - headline["interval_low"] > 1.5


def test_interval_allows_for_a_few_extreme_delays():
    # The same extreme stop every day: drawing whole days would always include it.
    rows = made_up_turns()
    first_of_day = ~rows["flight_date"].duplicated()
    rows.loc[first_of_day, ["sched_ground_min", "next_dep_delay"]] = [90, 400]
    headline = model.evaluate(rows, DATES)["headline"]
    assert headline["interval_high"] - headline["interval_low"] > 4


def test_slope_is_given_for_each_part_of_the_range():
    # Ground time only helps from 70 minutes on.
    rows = made_up_turns(noise=1)
    rows["next_dep_delay"] = 50 - np.maximum(rows["sched_ground_min"] - 70, 0)
    low, high = model.evaluate(rows, DATES)["headline"]["by_part"]
    assert low["absorbed_per_10_min_ground"] == pytest.approx(0, abs=0.1)
    assert high["absorbed_per_10_min_ground"] == pytest.approx(10, abs=0.1)


def test_fit_by_ground_time_shows_a_curve():
    # Ground time helps up to 60 minutes and not after, so one straight line cannot fit.
    rows = made_up_turns()
    rows["next_dep_delay"] = 60 - np.minimum(rows["sched_ground_min"], 60)
    errors = [b["mean_error_min"] for b in model.evaluate(rows, DATES)["fit_by_ground_time"]]
    assert errors[0] > 1 and min(errors) < -1 and errors[-1] > 1  # high, low, high


def test_turns_outside_the_ground_time_range_are_left_out():
    rows = made_up_turns()
    outside = rows.copy()
    outside["sched_ground_min"] = np.where(outside.index % 2, 39, 91)
    result = model.evaluate(pd.concat([rows, outside]), DATES)
    assert result["train_turns"] == 23 * 40
    assert result["headline"]["share_of_late_turns"] == 0.5
    assert result["headline"]["absorbed_per_10_min_ground"] == pytest.approx(2.0, abs=0.1)


def test_fit_by_ground_time_is_flat_when_a_straight_line_is_right():
    bins = model.evaluate(made_up_turns(noise=1), DATES)["fit_by_ground_time"]
    assert all(abs(b["mean_error_min"]) < 1 for b in bins)


def test_too_little_data_gives_no_result():
    rows = made_up_turns()
    assert model.evaluate(rows[rows["flight_date"] >= "2026-09-22"], DATES) is None  # 80 training
    assert model.evaluate(rows[rows["flight_date"] <= "2026-09-23"], DATES) is None  # 0 test
    assert model.evaluate(pd.DataFrame(), DATES) is None


def test_usable_turns_leaves_out_excluded_and_on_time_arrivals():
    flights = [{"flight_id": n, "flight_date": "2026-09-03",
                "crs_dep_local": datetime(2026, 9, 3, 10 + n)} for n in range(1, 5)]
    turn = {"airport": "ATL", "sched_ground_min": 60, "next_dep_delay": 5}
    turns = [
        {**turn, "next_flight_id": 2, "incoming_arr_delay": 15, "excluded_reason": None},
        {**turn, "next_flight_id": 3, "incoming_arr_delay": 14, "excluded_reason": None},
        {**turn, "next_flight_id": 4, "incoming_arr_delay": 50, "excluded_reason": "short_ground"},
    ]
    rows = model.usable_turns(flights, turns)
    assert rows["hour"].tolist() == [12]  # only the turn into flight 2
