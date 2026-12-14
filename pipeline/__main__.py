"""Run the whole pipeline:  python -m pipeline"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from pipeline import config
from pipeline.cascades import find_cascades
from pipeline.chains import build_chains
from pipeline.clean import load_flights
from pipeline.download import get_zip
from pipeline.errors import PipelineError
from pipeline.summary import build_summary
from pipeline.timezones import add_times, load_timezones


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__)
    parser.add_argument("--zip", type=Path, help="BTS zip to read (default: the one in data/raw)")
    parser.add_argument("--db", type=Path, default=config.DB_PATH, help="database to write")
    options = parser.parse_args(arguments)
    try:
        summary = run(options.zip or get_zip(), options.db)
    except PipelineError as error:
        print(error, file=sys.stderr)
        return 1
    print_report(summary)
    print(f"\nWrote {options.db}")
    return 0


def run(zip_path: Path, db_path: Path) -> dict:
    flights, counts = load_flights(zip_path)
    counts["clock_mismatches"] = add_times(flights, load_timezones())
    flights, turns = build_chains(flights)
    cascades = find_cascades(flights)
    summary = build_summary(counts, flights, turns, cascades)
    write_database(db_path, flights, turns, cascades, summary)
    return summary


# --- Writing the database -----------------------------------------------------

def write_database(db_path: Path, flights, turns, cascades, summary) -> None:
    """Write to a temporary file and rename it, so a failed run leaves the old database alone."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    partial = db_path.with_name(db_path.name + ".part")
    partial.unlink(missing_ok=True)
    con = sqlite3.connect(partial)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(config.SCHEMA_SQL.read_text())
    insert(con, "flights", [with_text_times(flight) for flight in flights])
    insert(con, "turns", turns)
    insert(con, "cascades", cascades)
    # allow_nan=False because NaN is not valid JSON and would break the web page.
    insert(con, "summary", [{"key": key, "value": json.dumps(value, allow_nan=False)}
                            for key, value in summary.items()])
    con.commit()
    con.close()
    partial.replace(db_path)


def insert(con, table: str, rows: list[dict]) -> None:
    """Insert dicts, using the column names from schema.sql as the keys to look up."""
    columns = [column[1] for column in con.execute(f"PRAGMA table_info({table})")]
    values = ", ".join(":" + name for name in columns)
    con.executemany(f"INSERT INTO {table} VALUES ({values})", rows)


def with_text_times(flight: dict) -> dict:
    row = dict(flight)
    for name in ("crs_dep", "dep", "crs_arr", "arr"):
        row[name + "_utc"] = flight[name + "_utc"].strftime("%Y-%m-%dT%H:%MZ")
        row[name + "_local"] = flight[name + "_local"].isoformat(timespec="minutes")
    return row


# --- The printed report -------------------------------------------------------

def print_report(summary: dict) -> None:
    for name, count in summary["row_counts"].items():
        print(f"{name:<28}{count:>9,}")
    print()
    result = summary["model"]
    if result is None:
        print("Model: not fitted, too few turns with a late arrival.")
        return
    headline = result["headline"]
    print(f"Between {headline['ground_min_from']} and {headline['ground_min_to']} min on the ground "
          f"({headline['share_of_late_turns']:.0%} of late arrivals),")
    print(f"each extra 10 min of scheduled ground time goes with "
          f"{headline['absorbed_per_10_min_ground']} more min of delay absorbed "
          f"(95% interval {headline['interval_low']} to {headline['interval_high']}).")
    print(f"Average error on the test days, in minutes (R2 {result['test_r2']}):")
    for name, error in result["test_mae_min"].items():
        print(f"  {name:<18}{error:>7}")
    if result["test_mae_min"]["model"] > min(result["test_mae_min"].values()):
        print("  A simple guess beats the model.")


if __name__ == "__main__":
    sys.exit(main())
