"""Find cascades: a late leg followed by several more late departures on the same aircraft."""

from itertools import groupby

from pipeline import config


def find_cascades(flights: list[dict]) -> list[dict]:
    """`flights` must be in the order build_chains returns them."""
    cascades = []
    for _, legs in groupby(flights, key=lambda f: f["chain_id"]):
        cascades.extend(cascades_in_chain(list(legs)))
    for cascade_id, cascade in enumerate(cascades, start=1):
        cascade["cascade_id"] = cascade_id
    return cascades


def cascades_in_chain(legs: list[dict]) -> list[dict]:
    cascades = []
    start = 0
    while start < len(legs):
        if not can_be_root(legs[start]):
            start += 1
            continue
        end = start + 1
        # A delay after a probable aircraft swap was not passed on by this aircraft.
        while end < len(legs) and departed_late(legs[end]) and not legs[end]["possible_swap"]:
            end += 1
        downstream = legs[start + 1:end]
        if len(downstream) >= config.MIN_DOWNSTREAM_LEGS:
            cascades.append(make_cascade(legs[start], downstream))
        start = end  # carry on after this run, so cascades never overlap
    return cascades


def departed_late(leg: dict) -> bool:
    return leg["dep_delay"] >= config.DELAY_THRESHOLD_MIN


def can_be_root(leg: dict) -> bool:
    return departed_late(leg) or leg["arr_delay"] >= config.DELAY_THRESHOLD_MIN


def make_cascade(root: dict, downstream: list[dict]) -> dict:
    return {
        "flight_date": root["flight_date"],
        "tail": root["tail"],
        "root_flight_id": root["flight_id"],
        "last_flight_id": downstream[-1]["flight_id"],
        "downstream_legs": len(downstream),
        "downstream_delay_min": sum(leg["dep_delay"] for leg in downstream),
    }
