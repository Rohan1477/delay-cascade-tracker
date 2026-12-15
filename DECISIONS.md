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
say nothing about planned ground time, so absorption and the model leave them out. Decision 29 covers
cascades.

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
would pull the ground-time effect toward zero. Decision 20 narrows this further.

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

## Pipeline details

**16. Delays are added in UTC, not in local time.**
Alternative: add them to the local clock time, which is an hour out on the day the clocks change.
Decision 31 covers how the results are checked.

**17. The airport time zone table is generated once and committed.**
Alternative: use the `airportsdata` package on every run. A committed file keeps results the same and
removes a dependency. `PBI` (West Palm Beach) is copied from its new code, `DJT`, because the 2024
file uses the old one.

**18. The download tries BTS first, then the Internet Archive's copy of the same file.**
Alternative: BTS only. BTS was down while this was built, and a reader should still be able to run
the pipeline.

## What the real data changed

**19. The 240-minute ground limit stays, but it is a cautious cutoff, not a natural gap.**
Alternative: 300 or 360 minutes. Same-airport gaps thin out smoothly past 240 and only rise again
beyond about 380, where hidden international trips probably sit. So some of the 373 gaps of 240 to
300 minutes are probably real waits that get cut. The limit changes little: 1,275 cascades at 240,
1,285 at 300, 1,292 at 360.

**20. The model covers scheduled ground time of 40 to 90 minutes only.**
Alternative: every turn, which gives 5.93 minutes per extra 10. That number mixes two situations. An
aircraft 20 minutes late can absorb only about 20 minutes, so on long stops extra time stops helping.
The 40 to 90 range holds 80% of the late arrivals that can be compared (48% of all) and gives 5.54.
A check on the test week first suggested that one line did not fit every stop. The range was then
picked by looking at the training days.
The line is still only a rough fit: 3.1 per extra 10 for stops of 40 to 70 minutes, and 8.7 for 70 to
90. Other reasonable choices give 4.70 (40 to 80 minutes), 4.76 (50 to 90) and 6.66 (a separate term for
every airport, where the model groups all non-hubs as "Other").

**21. The README and page say that a simple guess beats the model.**
Alternative: compare only with weaker guesses. On the held-out week the model is off by 12.06 minutes
on average. The incoming delay minus 6 minutes, the typical amount absorbed, is off by 10.64. The first
version compared the model only with "the next delay equals the incoming delay" (12.33), which made it
look better than it is. The model describes the link with ground time. It is not for prediction.

**22. Hour of day is four blocks, not a number.**
Alternative: one number from 0 to 23, which would assume delay rises by the same amount every hour.

**23. The interval is the wider of two ways of resampling.**
Alternative: resample whole days only, which was the first version and gave 4.70 to 6.56. Whole days
allow for weather shared by a day's stops. Single stops allow for a few extreme delays, which 23 days
are too few to show reliably. Neither is clearly right, so the wider limits are reported: 4.12 to 6.89.

## Web page

**24. The timeline axis counts hours from the first departure.**
Alternative: clock times. An aircraft crosses time zones, so one clock on the axis would disagree with
the local times written beside each bar.

**25. The page is plain HTML elements, with no chart library or build step.**
Alternative: a chart library or SVG. The labels stay real text, it works on a phone, and there is
nothing extra to install or explain. The same facts are also in a table.

**26. No "grew" or "shrank" figure is shown across a chain break or a probable swap.**
Alternative: show one anyway. Across a break we do not know what the aircraft did in between, and at a
swap the two delays are probably unrelated.

**27. The page ignores any answer that is not from its newest request.**
Alternative: cancel the older request. Without this, clicking quickly could show a slow earlier answer
under a later heading. A counter is the simplest way to prevent it.

**28. Hours with fewer than 500 departures get grey bars.**
Alternative: hide them. The 01:00 hour has 5 cascades from 64 departures, which would otherwise look
like the daily peak. The cutoff of 500 is a judgement.

**29. A cascade ends at a probable aircraft swap.**
Alternative: keep following the same tail number, which was the first rule used. On 11 April the top
cascade was then 1,415 minutes, of which 1,038 came from a flight due out 817 minutes before the
aircraft was due in. That delay was not passed on by this aircraft. The change cut the count from 1,335
to 1,276 and changed the top cascade on 13 of 30 days. The flight after a swap can start a new cascade.

## Changes after the independent review

**30. A chain breaks if the aircraft flew a flight filed under another date in between.**
Alternative: look at one date at a time, which was the first version. On 2 April, N915AT's last flight
left 901 minutes late, after two of the next day's flights. The tool showed the aircraft as parked and
ranked a false cascade first that day. There are 13 such breaks in the month.

**31. Times are checked against the file's elapsed minutes as well as its clock times.**
Alternative: clock times only, which was the first version. That check cannot notice a wrong time zone,
because the zone is used once in each direction and cancels out. The elapsed time between departure and
arrival can. It agrees on all but 1 of 82,569 flights, where the file's own fields differ by a minute.

**32. The model stays a least-squares regression.**
Alternative: a median regression, which a few extreme delays cannot pull. In three checks within the
training days its average error was 13.5, 12.2 and 11.0 minutes, against 18.8, 16.3 and 13.9 for this
model and 14.1, 13.1 and 12.1 for the best simple guess. It would give a headline of about 4.8. The
more familiar method was kept, with its weakness stated. The median version is listed as a next step.

**33. The airport table shows the typical stop beside the average.**
Alternative: averages only. LGA's average is -3.4, but its typical stop absorbed 4 minutes. A few delays
of many hours explain the difference.
