"""Put each aircraft's flights in order and join them into unbroken chains."""

from pipeline import config


def build_chains(flights: list[dict]) -> tuple[list[dict], list[dict]]:
    """Number the flights, mark where chains break, and return (flights, turns).

    A turn is two legs in a row in the same chain, with the aircraft on the ground in between.
    """
    # Number each aircraft's flights in the order flown, whatever date they are filed under.
    flights = sorted(flights, key=lambda f: (
        f["tail"], f["dep_utc"], f["crs_dep_utc"], f["flight_number"]))
    for number, flight in enumerate(flights):
        flight["flown_order"] = number
    flights.sort(key=lambda f: (f["flight_date"], f["tail"], f["flown_order"]))
    turns = []
    chain_id = 0
    previous = None
    for flight_id, flight in enumerate(flights, start=1):
        first_of_day = previous is None or not same_aircraft_day(previous, flight)
        reason = None if first_of_day else break_reason(previous, flight)
        if first_of_day or reason:
            chain_id += 1
        flight["flight_id"] = flight_id
        flight["day_seq"] = 1 if first_of_day else previous["day_seq"] + 1
        flight["chain_id"] = chain_id
        flight["break_before"] = reason
        flight["possible_swap"] = False  # used to find cascades; not stored in the database
        if not first_of_day and not reason:
            turn = make_turn(previous, flight)
            turns.append(turn)
            flight["possible_swap"] = turn["excluded_reason"] == "short_ground"
        previous = flight
    return flights, turns


def same_aircraft_day(a: dict, b: dict) -> bool:
    return a["tail"] == b["tail"] and a["flight_date"] == b["flight_date"]


def break_reason(previous: dict, flight: dict) -> str | None:
    if flight["flown_order"] != previous["flown_order"] + 1:
        return "other_date"  # a very late flight, with the next day's flights flown before it
    if previous["dest"] != flight["origin"]:
        return "airport_mismatch"
    if scheduled_ground_min(previous, flight) > config.MAX_GROUND_MIN:
        return "long_ground"
    return None


def scheduled_ground_min(previous: dict, flight: dict) -> int:
    """Minutes between scheduled arrival and next scheduled departure. Can be negative."""
    gap = flight["crs_dep_utc"] - previous["crs_arr_utc"]
    return round(gap.total_seconds() / 60)


def make_turn(previous: dict, flight: dict) -> dict:
    ground = scheduled_ground_min(previous, flight)
    return {
        "prev_flight_id": previous["flight_id"],
        "next_flight_id": flight["flight_id"],
        "airport": flight["origin"],
        "incoming_arr_delay": previous["arr_delay"],
        "sched_ground_min": ground,
        "next_dep_delay": flight["dep_delay"],
        "absorbed_min": previous["arr_delay"] - flight["dep_delay"],
        "excluded_reason": "short_ground" if ground < config.MIN_GROUND_MIN else None,
    }
