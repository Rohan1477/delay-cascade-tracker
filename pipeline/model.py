"""How much delay does extra scheduled ground time absorb?

A linear regression of the next leg's departure delay on four things: how late the aircraft
arrived, its scheduled ground time, the airport, and the time of day.
"""

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score

from pipeline import config


def usable_turns(flights: list[dict], turns: list[dict]) -> pd.DataFrame:
    """Turns where the aircraft arrived late, with the date and hour of the next leg."""
    flight_by_id = {f["flight_id"]: f for f in flights}
    rows = []
    for turn in turns:
        if turn["excluded_reason"]:
            continue
        if turn["incoming_arr_delay"] < config.MODEL_MIN_INCOMING_DELAY_MIN:
            continue
        next_flight = flight_by_id[turn["next_flight_id"]]
        rows.append({
            "flight_date": next_flight["flight_date"],
            "airport": turn["airport"],
            "hour": next_flight["crs_dep_local"].hour,
            "incoming_arr_delay": turn["incoming_arr_delay"],
            "sched_ground_min": turn["sched_ground_min"],
            "next_dep_delay": turn["next_dep_delay"],
        })
    return pd.DataFrame(rows)


def evaluate(rows: pd.DataFrame, dates: list[str]) -> dict | None:
    """Fit on the earlier dates, test on the last TEST_DAYS, and return the summary entry.

    `dates` is every operating day in the data, in order. Returns None if there is too little data.
    """
    if rows.empty:
        return None
    late_turns = len(rows)
    rows = rows[rows["sched_ground_min"].between(*config.MODEL_GROUND_RANGE_MIN)]
    share_of_late_turns = len(rows) / late_turns
    train_dates, test_dates = dates[:-config.TEST_DAYS], dates[-config.TEST_DAYS:]
    train = rows[rows["flight_date"].isin(train_dates)]
    test = rows[rows["flight_date"].isin(test_dates)]
    if len(train) < config.MIN_TRAINING_TURNS or test.empty:
        return None

    line = fit(train)
    actual = test["next_dep_delay"]
    predicted = line.predict(features(test))
    typical_absorbed = (train["incoming_arr_delay"] - train["next_dep_delay"]).median()
    low, high = bootstrap_interval(train)
    return {
        "train_turns": len(train),
        "test_turns": len(test),
        "train_dates": [train_dates[0], train_dates[-1]],
        "test_dates": [test_dates[0], test_dates[-1]],
        "min_incoming_delay_min": config.MODEL_MIN_INCOMING_DELAY_MIN,
        "test_mae_min": {
            "model": mean_error(actual, predicted),
            "typical_change": mean_error(actual, test["incoming_arr_delay"] - typical_absorbed),
            "same_as_incoming": mean_error(actual, test["incoming_arr_delay"]),
            "average_delay": mean_error(
                actual, np.full(len(test), train["next_dep_delay"].mean())),
        },
        "typical_absorbed_min": round(float(typical_absorbed), 1),
        "test_mean_error_min": round(float((actual - predicted).mean()), 2),
        "test_r2": round(r2_score(actual, predicted), 3),
        "headline": {
            "absorbed_per_10_min_ground": round(absorbed_per_10_min(line), 2),
            "interval_low": round(low, 2),
            "interval_high": round(high, 2),
            "interval_level": config.INTERVAL_LEVEL,
            "ground_min_from": config.MODEL_GROUND_RANGE_MIN[0],
            "ground_min_to": config.MODEL_GROUND_RANGE_MIN[1],
            "share_of_late_turns": round(share_of_late_turns, 3),
            "by_part": [slope_between(train, low, high) for low, high in config.MODEL_PARTS_MIN],
        },
        "fit_by_ground_time": fit_by_ground_time(test["sched_ground_min"], actual - predicted),
        "coefficients": {
            "intercept": round(float(line.intercept_), 4),
            "incoming_arr_delay": round(coefficient(line, "incoming_arr_delay"), 4),
            "sched_ground_min": round(coefficient(line, "sched_ground_min"), 4),
        },
    }


def features(rows: pd.DataFrame) -> pd.DataFrame:
    """The regression inputs: two numbers, then a 0/1 column per hub and per hour block.

    "Other" airports and departures before 10:00 have no column. They are the starting point
    (the intercept) that the other columns are measured against. The hour is in blocks because
    delay does not rise by the same amount every hour.
    """
    columns = {
        "incoming_arr_delay": rows["incoming_arr_delay"],
        "sched_ground_min": rows["sched_ground_min"],
    }
    for hub in config.HUBS:
        columns["airport_" + hub] = rows["airport"] == hub
    block = sum((rows["hour"] >= start).astype(int) for start in config.HOUR_BLOCK_STARTS)
    for number, start in enumerate(config.HOUR_BLOCK_STARTS, start=1):
        columns[f"hour_from_{start}"] = block == number
    return pd.DataFrame(columns).astype(float)


def fit(rows: pd.DataFrame) -> LinearRegression:
    return LinearRegression().fit(features(rows), rows["next_dep_delay"])


def coefficient(line: LinearRegression, name: str) -> float:
    return float(line.coef_[list(line.feature_names_in_).index(name)])


def absorbed_per_10_min(line: LinearRegression) -> float:
    """Less delay on the next departure is more delay absorbed, hence the minus sign."""
    return -10 * coefficient(line, "sched_ground_min")


def slope_between(train: pd.DataFrame, low: int, high: int) -> dict:
    """The same result fitted on part of the range, to show whether one slope suits all of it."""
    part = train[train["sched_ground_min"].between(low, high)]
    return {"ground_min_from": low, "ground_min_to": high,
            "absorbed_per_10_min_ground": round(absorbed_per_10_min(fit(part)), 1)}


def mean_error(actual, predicted) -> float:
    return round(float(mean_absolute_error(actual, predicted)), 2)


def bootstrap_interval(train: pd.DataFrame) -> tuple[float, float]:
    """Refit on random samples of the training data and take the middle 95% of the answers.

    Done two ways, and the wider limits are kept. Drawing whole days allows for weather and
    congestion shared by a day's stops. Drawing single stops allows for a few extreme delays,
    which 23 days are too few to show reliably.
    """
    rng = np.random.default_rng(config.RANDOM_SEED)
    days = [day for _, day in train.groupby("flight_date")]
    by_day, by_stop = [], []
    for _ in range(config.BOOTSTRAP_SAMPLES):
        picked = rng.integers(len(days), size=len(days))
        by_day.append(absorbed_per_10_min(fit(pd.concat([days[i] for i in picked]))))
        picked = rng.integers(len(train), size=len(train))
        by_stop.append(absorbed_per_10_min(fit(train.iloc[picked])))
    tail = (1 - config.INTERVAL_LEVEL) / 2
    limits = [np.quantile(answers, [tail, 1 - tail]) for answers in (by_day, by_stop)]
    return float(min(low for low, _ in limits)), float(max(high for _, high in limits))


def fit_by_ground_time(ground: pd.Series, errors: pd.Series) -> list[dict]:
    """Average of (actual - predicted) at different ground times, on the test days.

    If a straight line is adequate these are all near zero. A pattern such as high, low, high
    means the effect of ground time changes along the way.
    """
    edges = config.MODEL_GROUND_BINS_MIN
    bins = []
    for low, high in zip(edges, edges[1:]):
        is_last = high == edges[-1]  # the last bin includes its upper edge
        in_bin = (ground >= low) & ((ground < high) | (is_last & (ground == high)))
        if in_bin.any():
            bins.append({
                "ground_min_from": low,
                "ground_min_to": high,
                "turns": int(in_bin.sum()),
                "mean_error_min": round(float(errors[in_bin].mean()), 2),
            })
    return bins
