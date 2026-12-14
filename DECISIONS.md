# Decisions

Each entry gives the choice, the main alternative, and why. Values live in `pipeline/config.py`.

## Data

**1. April 2024, not the latest month.**
Alternative: September 2026, the latest month released when this was built. The BTS download site was
down for everyone at the time (December 2026), with no date for its return. April 2024 was the newest
complete month of the original BTS files found in the Internet Archive. The spec asks for a recent
month, so this is a compromise, and the README says so. To use another month, change `YEAR` and
`MONTH` in `pipeline/config.py`. The file used has SHA-256
`d8b1e88626a7375d351962917fe5ec132660c1636dc8b91f778627c769e0e15a`.

**2. The operating day is the file's `FlightDate`.**
Alternative: a UTC day, or a cutoff such as 3 a.m. `FlightDate` is what BTS and travellers use, and
it makes the date in the API unambiguous. The cost is that a delay is not followed overnight.

**3. Actual times are the scheduled UTC time plus the reported delay.**
Alternative: parse `DepTime` and `ArrTime`. Those are clock times with no date, so a flight due at
23:50 that leaves at 00:20 needs its date guessed. The delay field has no such ambiguity. The clock
times are used to check the result instead.

## Chains

**4. A chain breaks when scheduled ground time is over 240 minutes.**
Alternative: only the airport check in the spec. The dataset covers domestic flights only, so an
aircraft that flies ATL-Cancun-ATL between two domestic legs passes that check while looking parked.
A long gap is the only sign of it. The cost is that some aircraft really do sit that long.

**5. Pairs with under 20 minutes of scheduled ground time are flagged, not dropped.**
Alternative: treat them as normal. Too little or negative ground time means the two legs were
probably not planned for the same aircraft. They did happen, so they stay in the timeline, but they
say nothing about planned ground time, so absorption and the model leave them out.

## Cascades

**6. Late legs must be back to back.**
Alternative: allow on-time legs in between. An on-time departure shows the aircraft recovered, so a
later delay probably has another cause.

**7. The root is the first leg that departs or arrives at least 15 minutes late.**
Alternative: departure only. A flight can leave on time and lose 40 minutes in the air. Counting
departures only would blame the next leg.

## Model

**8. Fit only on pairs where the incoming flight arrived at least 15 minutes late.**
Alternative: use every pair. An on-time arrival has no delay to absorb, so including those pairs
would pull the ground-time effect toward zero.

**9. Hold out the last 7 days, not random rows.**
Alternative: a random split. Flights on the same day share weather and congestion, so a random split
leaks information and makes the error look better than it is.

## Deployment

**10. AWS Lambda with a function URL, and SQLite inside the zip.**
Alternative: a small Lightsail server. The data is read-only and one month long, so it can ship with
the code. HTTPS is included and there is no server to patch. The cost is a slower first request
after idle time.

## API

**11. Each request opens its own read-only database connection.**
Alternative: one shared connection. FastAPI runs these endpoints in several threads, and a SQLite
connection refuses to be used from a thread that did not create it. Opening a local file is cheap.

**12. The database is opened with `immutable=1`.**
Alternative: read-only mode alone. This tells SQLite the file cannot change, so it needs no lock
files, which suits Lambda's read-only disk. The cost is that the API should be restarted after the
pipeline rebuilds the database.

**13. Dates are checked by hand against `YYYY-MM-DD`.**
Alternative: FastAPI's own `date` type, which also accepts looser forms. The same check gives a
plain error sentence that the page can show as it is.

**14. Cascades with equal delay are ordered by tail number, then by the earlier root leg.**
Alternative: leave the order to the database. A fixed rule means the same date always gives the same
list.

**15. Any database error returns 503 and is logged.**
Alternative: handle it only in `/health`. Every endpoint then fails the same way if the file is
missing or damaged. The cost is that a mistake in our own SQL also shows as 503, so check the log.
