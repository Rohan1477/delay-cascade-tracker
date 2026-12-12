"""A small database with hand-worked answers, independent of the pipeline code.

Four aircraft-days. Times are scheduled local times with their UTC offset.

N101DL, 3 Sep: one unbroken chain. Leg 1 leaves on time but arrives 40 late, so it is the
    root. Legs 2 and 3 leave 35 and 20 late, leg 4 leaves 3 late and ends the cascade.
    Cascade: 2 downstream legs, 55 minutes.
N202DL, 3 Sep: crosses three time zones and midnight. Root leg 1, then 30 + 45 + 60 = 135
    minutes over 3 legs. Leg 5 is also late, but leaves from LGA when leg 4 landed at JFK,
    so the chain breaks and leg 5 does not count.
N303DL, 3 Sep: leg 2 has 10 minutes of scheduled ground time (excluded turn). Leg 3 follows
    355 minutes on the ground (break). Only one late leg after the root, so no cascade.
N101DL, 4 Sep: a single early flight. No cascades that day.
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = Path(__file__).resolve().parent / "fixtures" / "examples"

# id, date, tail, flight, origin, dest, seq, chain, break, sched dep, sched arr,
# dep delay, arr delay, causes (carrier, weather, nas, security, late aircraft)
FLIGHTS = [
    (1, "2026-09-03", "N101DL", "1001", "ATL", "MCO", 1, 1, None,
     "2026-09-03T08:00-04:00", "2026-09-03T09:30-04:00", 0, 40, (0, 0, 40, 0, 0)),
    (2, "2026-09-03", "N101DL", "1002", "MCO", "ATL", 2, 1, None,
     "2026-09-03T10:20-04:00", "2026-09-03T11:55-04:00", 35, 30, (0, 0, 0, 0, 30)),
    (3, "2026-09-03", "N101DL", "1003", "ATL", "LGA", 3, 1, None,
     "2026-09-03T13:00-04:00", "2026-09-03T15:15-04:00", 20, 18, (0, 0, 0, 0, 18)),
    (4, "2026-09-03", "N101DL", "1004", "LGA", "ATL", 4, 1, None,
     "2026-09-03T16:15-04:00", "2026-09-03T18:50-04:00", 3, -5, None),
    (5, "2026-09-03", "N101DL", "1005", "ATL", "ORD", 5, 1, None,
     "2026-09-03T20:00-04:00", "2026-09-03T21:00-05:00", 0, 0, None),
    (6, "2026-09-03", "N202DL", "2001", "SEA", "MSP", 1, 2, None,
     "2026-09-03T07:00-07:00", "2026-09-03T12:20-05:00", 25, 20, (20, 0, 0, 0, 0)),
    (7, "2026-09-03", "N202DL", "2002", "MSP", "DTW", 2, 2, None,
     "2026-09-03T13:20-05:00", "2026-09-03T16:05-04:00", 30, 28, (8, 0, 0, 0, 20)),
    (8, "2026-09-03", "N202DL", "2003", "DTW", "BOS", 3, 2, None,
     "2026-09-03T17:00-04:00", "2026-09-03T18:50-04:00", 45, 50, (0, 22, 0, 0, 28)),
    (9, "2026-09-03", "N202DL", "2004", "BOS", "JFK", 4, 2, None,
     "2026-09-03T19:45-04:00", "2026-09-03T21:05-04:00", 60, 55, (5, 0, 0, 0, 50)),
    (10, "2026-09-03", "N202DL", "2005", "LGA", "DTW", 5, 3, "airport_mismatch",
     "2026-09-03T22:30-04:00", "2026-09-04T00:25-04:00", 40, 35, (35, 0, 0, 0, 0)),
    (11, "2026-09-03", "N303DL", "3001", "ATL", "MIA", 1, 4, None,
     "2026-09-03T07:00-04:00", "2026-09-03T08:55-04:00", 0, 16, (0, 0, 16, 0, 0)),
    (12, "2026-09-03", "N303DL", "3002", "MIA", "ATL", 2, 4, None,
     "2026-09-03T09:05-04:00", "2026-09-03T11:05-04:00", 45, 40, (24, 0, 0, 0, 16)),
    (13, "2026-09-03", "N303DL", "3003", "ATL", "TPA", 3, 5, "long_ground",
     "2026-09-03T17:00-04:00", "2026-09-03T18:30-04:00", 14, 10, None),
    (14, "2026-09-04", "N101DL", "1006", "ORD", "ATL", 1, 6, None,
     "2026-09-04T08:00-05:00", "2026-09-04T11:00-04:00", -5, -12, None),
]

# prev, next, airport, incoming, scheduled ground, next dep delay, absorbed, excluded
TURNS = [
    (1, 2, "MCO", 40, 50, 35, 5, None),
    (2, 3, "ATL", 30, 65, 20, 10, None),
    (3, 4, "LGA", 18, 60, 3, 15, None),
    (4, 5, "ATL", -5, 70, 0, -5, None),
    (6, 7, "MSP", 20, 60, 30, -10, None),
    (7, 8, "DTW", 28, 55, 45, -17, None),
    (8, 9, "BOS", 50, 55, 60, -10, None),
    (11, 12, "MIA", 16, 10, 45, -29, "short_ground"),
]

# id, date, tail, root, last, downstream legs, downstream minutes
CASCADES = [
    (1, "2026-09-03", "N101DL", 1, 3, 2, 55),
    (2, "2026-09-03", "N202DL", 6, 9, 3, 135),
]


def _utc(local: datetime) -> str:
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def build(path) -> None:
    """Write the fixture database to `path`."""
    con = sqlite3.connect(path)
    con.executescript((ROOT / "pipeline" / "schema.sql").read_text())
    for (fid, date, tail, number, origin, dest, seq, chain, brk,
         crs_dep, crs_arr, dep_delay, arr_delay, causes) in FLIGHTS:
        sched_dep, sched_arr = map(datetime.fromisoformat, (crs_dep, crs_arr))
        times = [sched_dep, sched_dep + timedelta(minutes=dep_delay),
                 sched_arr, sched_arr + timedelta(minutes=arr_delay)]
        row = (fid, date, tail, number, origin, dest, seq, chain, brk,
               *[_utc(t) for t in times],
               *[t.isoformat(timespec="minutes") for t in times],
               dep_delay, arr_delay, *(causes or (None,) * 5))
        con.execute(f"INSERT INTO flights VALUES ({','.join('?' * len(row))})", row)
    con.executemany("INSERT INTO turns VALUES (?,?,?,?,?,?,?,?)", TURNS)
    con.executemany("INSERT INTO cascades VALUES (?,?,?,?,?,?,?)", CASCADES)
    summary = json.loads((EXAMPLES / "summary.json").read_text())
    con.executemany("INSERT INTO summary VALUES (?,?)",
                    [(k, json.dumps(v)) for k, v in summary.items()])
    con.commit()
    con.close()


if __name__ == "__main__":
    import sys

    build(sys.argv[1])
