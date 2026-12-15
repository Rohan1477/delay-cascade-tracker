"""The precomputed results that GET /summary returns."""

from collections import Counter
from statistics import mean, median

from pipeline import config, model


def build_summary(counts: dict, flights: list[dict], turns: list[dict],
                  cascades: list[dict]) -> dict:
    """`counts` holds the row counts from cleaning and the clock check."""
    dates = sorted({f["flight_date"] for f in flights})
    return {
        "meta": meta(dates, cascades),
        "row_counts": {**counts, **chain_counts(flights, turns, cascades)},
        "absorption_by_hub": absorption_by_hub(turns),
        "cascade_starts_by_hour": cascade_starts_by_hour(flights, cascades),
        "model": model.evaluate(model.usable_turns(flights, turns), dates),
    }


def meta(dates: list[str], cascades: list[dict]) -> dict:
    # The page opens on the longest cascade, so there is something to see without a click.
    longest = max(cascades, default=None,
                  key=lambda c: (c["downstream_legs"], c["downstream_delay_min"]))
    return {
        "carrier": config.CARRIER,
        "month": dates[0][:7],
        "dates": dates,
        "default_date": longest["flight_date"] if longest else dates[0],
        "default_tail": longest["tail"] if longest else None,
        "delay_threshold_min": config.DELAY_THRESHOLD_MIN,
        "max_ground_min": config.MAX_GROUND_MIN,
        "min_ground_min": config.MIN_GROUND_MIN,
    }


def chain_counts(flights: list[dict], turns: list[dict], cascades: list[dict]) -> dict:
    breaks = Counter(f["break_before"] for f in flights)
    return {
        "chains": len({f["chain_id"] for f in flights}),
        "breaks_airport_mismatch": breaks["airport_mismatch"],
        "breaks_long_ground": breaks["long_ground"],
        "breaks_other_date": breaks["other_date"],
        "turns": len(turns),
        "turns_excluded_short_ground": sum(t["excluded_reason"] is not None for t in turns),
        "cascades": len(cascades),
    }


def absorption_by_hub(turns: list[dict]) -> list[dict]:
    """Average delay absorbed on the ground, for aircraft that arrived late."""
    late_turns = [t for t in turns if not t["excluded_reason"]
                  and t["incoming_arr_delay"] >= config.DELAY_THRESHOLD_MIN]
    result = []
    for airport in (*config.HUBS, "Other"):
        here = [t for t in late_turns if hub_or_other(t["airport"]) == airport]
        if here:
            result.append({
                "airport": airport,
                "turns": len(here),
                "mean_incoming_delay": round(mean(t["incoming_arr_delay"] for t in here), 1),
                "mean_absorbed": round(mean(t["absorbed_min"] for t in here), 1),
                # A few very long delays can move the mean a lot, so give the typical stop too.
                "median_absorbed": round(median(t["absorbed_min"] for t in here), 1),
                "median_ground_min": round(median(t["sched_ground_min"] for t in here), 1),
            })
    return result


def hub_or_other(airport: str) -> str:
    return airport if airport in config.HUBS else "Other"


def cascade_starts_by_hour(flights: list[dict], cascades: list[dict]) -> list[dict]:
    """By scheduled local departure hour: all departures, and those that started a cascade."""
    flight_by_id = {f["flight_id"]: f for f in flights}
    departures = Counter(f["crs_dep_local"].hour for f in flights)
    starts = Counter(flight_by_id[c["root_flight_id"]]["crs_dep_local"].hour for c in cascades)
    return [{"hour": hour, "departures": departures[hour], "cascades": starts[hour]}
            for hour in sorted(departures)]
