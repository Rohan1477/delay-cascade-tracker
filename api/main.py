"""The web API. It only reads the SQLite file that the pipeline writes.

Every error response is {"detail": "<plain sentence>"}.
"""

import datetime
import json
import logging
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT_DIR = Path(__file__).resolve().parent.parent
TOP_CASCADES = 10

logger = logging.getLogger(__name__)
app = FastAPI(title="Delay Cascade Tracker")


# --- Database ---------------------------------------------------------------

def open_db():
    """Open a new connection. Each request uses its own, so threads never share one."""
    path = Path(os.environ.get("CASCADES_DB", ROOT_DIR / "data" / "cascades.db"))
    # immutable=1 tells SQLite the file cannot change, so it needs no lock files.
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row  # lets us read columns by name
    return con


# --- Errors -----------------------------------------------------------------

@app.exception_handler(sqlite3.Error)
def database_error(request, exc):
    logger.error("Database error", exc_info=exc)
    return JSONResponse({"detail": "The database cannot be read."}, status_code=503)


@app.exception_handler(RequestValidationError)
def missing_parameter(request, exc):
    # Every parameter is a plain string, so the only way to fail is to leave one out.
    names = ", ".join(error["loc"][-1] for error in exc.errors())
    return JSONResponse({"detail": f"Missing required parameter: {names}."}, status_code=422)


@app.exception_handler(Exception)
def unexpected_error(request, exc):
    # The server still logs the traceback after this response is sent.
    return JSONResponse({"detail": "Something went wrong on the server."}, status_code=500)


def check_date(con, text):
    """Raise 422 if `text` is not a YYYY-MM-DD date, or 404 if the data does not cover it."""
    try:
        # fromisoformat also accepts forms like 20260903, so check it converts back the same.
        valid = str(datetime.date.fromisoformat(text)) == text
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(422, "The date must be a real date written as YYYY-MM-DD.")
    first, last = con.execute("SELECT MIN(flight_date), MAX(flight_date) FROM flights").fetchone()
    if not first <= text <= last:  # dates in this format sort correctly as text
        raise HTTPException(404, f"No data for {text}. The data covers {first} to {last}.")


# --- Endpoints --------------------------------------------------------------

@app.get("/health")
def health():
    with closing(open_db()) as con:
        con.execute("SELECT flight_id FROM flights LIMIT 1").fetchone()
    return {"status": "ok"}


@app.get("/cascades")
def cascades(date: str):
    """The day's worst cascades, by total minutes of downstream delay."""
    with closing(open_db()) as con:
        check_date(con, date)
        total = con.execute(
            "SELECT COUNT(*) FROM cascades WHERE flight_date = ?", (date,)
        ).fetchone()[0]
        # Ties go to the lower tail number, then the earlier root leg.
        rows = con.execute(
            """SELECT c.tail, c.downstream_legs, c.downstream_delay_min,
                      root.day_seq AS root_seq, last.day_seq AS last_seq,
                      root.flight_number, root.origin, root.dest,
                      root.crs_dep_local, root.dep_delay, root.arr_delay
               FROM cascades c
               JOIN flights root ON root.flight_id = c.root_flight_id
               JOIN flights last ON last.flight_id = c.last_flight_id
               WHERE c.flight_date = ?
               ORDER BY c.downstream_delay_min DESC, c.tail, root.day_seq
               LIMIT ?""",
            (date, TOP_CASCADES),
        ).fetchall()
        ranked = [
            {
                "rank": rank,
                "tail": row["tail"],
                "route": find_route(con, date, row),
                "root": {
                    "flight_number": row["flight_number"],
                    "origin": row["origin"],
                    "dest": row["dest"],
                    "scheduled_departure": row["crs_dep_local"],
                    "dep_delay": row["dep_delay"],
                    "arr_delay": row["arr_delay"],
                },
                "downstream_legs": row["downstream_legs"],
                "downstream_delay_min": row["downstream_delay_min"],
            }
            for rank, row in enumerate(rows, start=1)
        ]
    return {"date": date, "total": total, "cascades": ranked}


def find_route(con, date, cascade):
    """List the airports from the root leg's origin to the last leg's destination."""
    legs = con.execute(
        """SELECT dest FROM flights
           WHERE tail = ? AND flight_date = ? AND day_seq BETWEEN ? AND ?
           ORDER BY day_seq""",
        (cascade["tail"], date, cascade["root_seq"], cascade["last_seq"]),
    )
    return [cascade["origin"]] + [leg["dest"] for leg in legs]


@app.get("/chain")
def chain(tail: str, date: str):
    """One aircraft's day: every leg, scheduled against actual."""
    tail = tail.strip().upper()
    if not tail:
        raise HTTPException(422, "The tail number must not be empty.")
    with closing(open_db()) as con:
        check_date(con, date)
        # LEFT JOIN keeps legs that have no turn before them.
        legs = con.execute(
            """SELECT f.*, t.prev_flight_id, t.sched_ground_min, t.incoming_arr_delay,
                      t.absorbed_min, t.excluded_reason
               FROM flights f LEFT JOIN turns t ON t.next_flight_id = f.flight_id
               WHERE f.tail = ? AND f.flight_date = ?
               ORDER BY f.day_seq""",
            (tail, date),
        ).fetchall()
        if not legs:
            raise HTTPException(404, f"No flights for that tail number on {date}.")
        found = con.execute(
            """SELECT root.day_seq AS root_seq, last.day_seq AS last_seq,
                      c.downstream_legs, c.downstream_delay_min
               FROM cascades c
               JOIN flights root ON root.flight_id = c.root_flight_id
               JOIN flights last ON last.flight_id = c.last_flight_id
               WHERE c.tail = ? AND c.flight_date = ?
               ORDER BY root.day_seq""",
            (tail, date),
        ).fetchall()
    return {
        "tail": tail,
        "date": date,
        "cascades": [dict(row) for row in found],
        "legs": [format_leg(row) for row in legs],
    }


def format_leg(row):
    causes = {
        "carrier": row["carrier_delay"],
        "weather": row["weather_delay"],
        "nas": row["nas_delay"],
        "security": row["security_delay"],
        "late_aircraft": row["late_aircraft_delay"],
    }
    if all(minutes is None for minutes in causes.values()):
        causes = None
    turn = None
    if row["prev_flight_id"] is not None:
        turn = {
            "sched_ground_min": row["sched_ground_min"],
            "incoming_arr_delay": row["incoming_arr_delay"],
            "absorbed_min": row["absorbed_min"],
            "excluded_reason": row["excluded_reason"],
        }
    return {
        "seq": row["day_seq"],
        "flight_number": row["flight_number"],
        "origin": row["origin"],
        "dest": row["dest"],
        "scheduled_departure": row["crs_dep_local"],
        "actual_departure": row["dep_local"],
        "scheduled_arrival": row["crs_arr_local"],
        "actual_arrival": row["arr_local"],
        "dep_delay": row["dep_delay"],
        "arr_delay": row["arr_delay"],
        "causes": causes,
        "break_before": row["break_before"],
        "turn_before": turn,
    }


@app.get("/summary")
def summary():
    """Results the pipeline worked out in advance, stored as one JSON value per key."""
    with closing(open_db()) as con:
        rows = con.execute("SELECT key, value FROM summary").fetchall()
    return {row["key"]: json.loads(row["value"]) for row in rows}


# --- Web page ---------------------------------------------------------------

# Last, because a mount at "/" catches every path not matched above.
# check_dir=False lets the API start even if web/ is missing.
app.mount("/", StaticFiles(directory=ROOT_DIR / "web", html=True, check_dir=False))
