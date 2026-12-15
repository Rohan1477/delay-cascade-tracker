"""Turn the file's local clock times into exact instants.

BTS gives each time as hhmm on the clock at that airport, with one date for the whole flight.

To rebuild airport_timezones.csv:  python -m pipeline.timezones
"""

import csv
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pipeline import config
from pipeline.errors import PipelineError

# The United States and its territories, as airportsdata labels them.
US_COUNTRY_CODES = {"US", "PR", "VI", "GU", "AS", "MP", "UM"}
# Old code -> new code, for airports that airportsdata lists only under the new one.
# BTS files from before the change still use the old code.
RENAMED_AIRPORTS = {"PBI": "DJT"}  # West Palm Beach


# --- The airport table --------------------------------------------------------

def write_timezone_csv(path=config.AIRPORT_TIMEZONES_CSV) -> None:
    import airportsdata  # only needed here, so a normal run does not depend on it

    airports = airportsdata.load("IATA")
    zones = {code: airport["tz"] for code, airport in airports.items()
             if airport["country"] in US_COUNTRY_CODES}
    for old_code, new_code in RENAMED_AIRPORTS.items():
        zones[old_code] = zones[new_code]
    with open(path, "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["airport", "timezone"])
        writer.writerows(sorted(zones.items()))


def load_timezones(path=config.AIRPORT_TIMEZONES_CSV) -> dict[str, ZoneInfo]:
    with open(path, newline="") as file:
        return {row["airport"]: ZoneInfo(row["timezone"]) for row in csv.DictReader(file)}


# --- Converting one time ------------------------------------------------------

def clock_minutes(hhmm: str) -> int:
    """'0830' -> 510. '2400' -> 1440, which is midnight at the end of the day."""
    hours, minutes = divmod(int(hhmm), 100)
    return hours * 60 + minutes


def to_utc(day: date, hhmm: str, zone: ZoneInfo) -> datetime:
    midnight = datetime(day.year, day.month, day.day)
    local = midnight + timedelta(minutes=clock_minutes(hhmm))
    return local.replace(tzinfo=zone).astimezone(timezone.utc)


def scheduled_arrival(day: date, hhmm: str, zone: ZoneInfo, departure: datetime) -> datetime:
    """The file has no arrival date, so use the flight date unless that is before departure.

    Both are compared in UTC: a westbound flight can land at an earlier clock time than it left.
    """
    arrival = to_utc(day, hhmm, zone)
    if arrival <= departure:
        arrival = to_utc(day + timedelta(days=1), hhmm, zone)
    return arrival


# --- Converting flights -------------------------------------------------------

def add_times(flights: list[dict], zones: dict[str, ZoneInfo]) -> dict:
    """Add UTC and local times to every flight, and count those that disagree with the file.

    The clock check catches a wrong date or delay. It cannot catch a wrong time zone, because the
    zone is used once in each direction and cancels out. The elapsed-time check can.
    """
    airports = {f["origin"] for f in flights} | {f["dest"] for f in flights}
    unknown = sorted(airports - zones.keys())
    if unknown:
        raise PipelineError(
            f"No time zone for airport {', '.join(unknown)}. "
            f"Add it to {config.AIRPORT_TIMEZONES_CSV}."
        )
    counts = {"clock_mismatches": 0, "elapsed_mismatches": 0}
    for flight in flights:
        add_times_to_flight(flight, zones[flight["origin"]], zones[flight["dest"]])
        counts["clock_mismatches"] += not clocks_match(flight)
        counts["elapsed_mismatches"] += not elapsed_matches(flight)
    return counts


def add_times_to_flight(flight: dict, origin_zone: ZoneInfo, dest_zone: ZoneInfo) -> None:
    day = date.fromisoformat(flight["flight_date"])
    crs_dep = to_utc(day, flight["crs_dep_time"], origin_zone)
    crs_arr = scheduled_arrival(day, flight["crs_arr_time"], dest_zone, crs_dep)
    # Delays are added in UTC. Adding them to a local time is an hour out if the clocks change.
    dep = crs_dep + timedelta(minutes=flight["dep_delay"])
    arr = crs_arr + timedelta(minutes=flight["arr_delay"])

    for name, instant, zone in [
        ("crs_dep", crs_dep, origin_zone),
        ("dep", dep, origin_zone),
        ("crs_arr", crs_arr, dest_zone),
        ("arr", arr, dest_zone),
    ]:
        flight[name + "_utc"] = instant
        flight[name + "_local"] = instant.astimezone(zone)


def clocks_match(flight: dict) -> bool:
    """Do our actual times show the same clock time as the file's DepTime and ArrTime?"""
    return (same_clock(flight["dep_local"], flight["dep_time"])
            and same_clock(flight["arr_local"], flight["arr_time"]))


def elapsed_matches(flight: dict) -> bool:
    """Do our departure and arrival instants lie as far apart as the file says?"""
    return (lasted(flight["crs_dep_utc"], flight["crs_arr_utc"], flight["crs_elapsed_min"])
            and lasted(flight["dep_utc"], flight["arr_utc"], flight["elapsed_min"]))


def lasted(start: datetime, end: datetime, minutes: int | None) -> bool:
    return minutes is None or end - start == timedelta(minutes=minutes)


def same_clock(local: datetime, hhmm: str) -> bool:
    # % 1440 because the file writes midnight as 2400 and we write it as 00:00.
    return local.hour * 60 + local.minute == clock_minutes(hhmm) % 1440


if __name__ == "__main__":
    write_timezone_csv()
