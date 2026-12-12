# Delay Cascade Tracker — Project Spec

## Goal
A small, deployed web tool that shows how a delay follows a Delta aircraft through its day,
built on public US DOT data. Audience: an engineering hiring manager who will spend about
two minutes on the demo and five on the README. Favor small and working over ambitious.

## Data
- Source: US DOT Bureau of Transportation Statistics, "Reporting Carrier On-Time Performance".
- Monthly zipped CSV. Expected download pattern (confirm it still works before relying on it):
  `https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{YYYY}_{M}.zip`
- Use ONE recent full month. Filter to `Reporting_Airline == "DL"` (Delta mainline only).
- Fields needed: FlightDate, Reporting_Airline, Tail_Number, Flight_Number_Reporting_Airline,
  Origin, Dest, CRSDepTime, DepTime, DepDelay, CRSArrTime, ArrTime, ArrDelay, Cancelled,
  Diverted, CarrierDelay, WeatherDelay, NASDelay, SecurityDelay, LateAircraftDelay.
- Public data only. Do not scrape delta.com or any Delta app. No Delta logos or branding.

## Core logic
1. **Clean**: drop cancelled/diverted flights and rows with no tail number (count and report how many).
2. **Time zones**: all times in the file are local to each airport. Convert to UTC using an
   airport-to-timezone table before ordering or comparing flights. Handle arrivals after midnight.
3. **Chains**: group by Tail_Number and operating day, sort by actual departure (UTC), and build
   each aircraft's ordered list of legs. Verify continuity (leg N destination == leg N+1 origin);
   break the chain where it does not hold.
4. **Carry-over**: for each consecutive pair, record incoming ArrDelay, scheduled ground time,
   next DepDelay, and absorbed = incoming ArrDelay - next DepDelay.
5. **Cascades**: a cascade is a chain segment where a leg's delay of >= 15 min is followed by
   2 or more later legs on the same aircraft that also depart >= 15 min late. Store the root leg,
   number of downstream legs, and total downstream delay minutes. Make the threshold a config value.
6. **Model**: a simple, explainable regression predicting next-leg departure delay from incoming
   arrival delay, scheduled ground time, airport, and hour of day. Hold out a test split and
   report error honestly. Headline output: minutes of delay absorbed per extra 10 minutes of
   scheduled ground time.

## Deliverables
- `pipeline/`: download, clean, build chains, write to SQLite. One command to run end to end.
- `api/`: small Python API (FastAPI) with endpoints:
  - `GET /health`
  - `GET /cascades?date=YYYY-MM-DD` — top 10 cascades that day by total downstream delay
  - `GET /chain?tail=...&date=...` — one aircraft's day, scheduled vs actual per leg
  - `GET /summary` — absorption by hub, cascade start by hour of day, model headline
- `web/`: one plain page. Date picker, ranked cascade list, and a timeline view of one aircraft's
  day showing delay growing or shrinking at each stop. No design polish beyond readable.
- `tests/`: unit tests for time-zone conversion, chain building, continuity breaks, and cascade
  detection, using small hand-made fixtures with known answers.
- `README.md`: the plan, what was built, results, limitations, what I'd do next, and a clear
  statement that it was built with Claude Code.
- Deployment instructions for AWS (smallest reasonable setup). Do NOT create cloud resources or
  spend money without asking me first.

## Limitations to state in the README
- Mainline only: Delta Connection flights are reported under regional carriers' codes.
- Aircraft swaps: the data shows the result of a swap, not the decision behind it.
- Some rows lack tail numbers.
- Airlines already report "late aircraft" as a delay cause; this tool's addition is tracing
  whole chains per aircraft.
- Findings describe what the public data shows. No claims about Delta's internal systems and
  no recommendations about how Delta should schedule.

## How to work
- Start by writing `PLAN.md` with numbered steps and a checklist. Wait for my approval.
- A step is done only when its tests pass. Commit after each step with a clear message.
- Use subagents for the independent parts (pipeline, API, web page) once the data schema is fixed.
- Before finishing, have a fresh subagent review the code and README for bugs and overclaims.
- Keep a `DECISIONS.md` log: each non-obvious choice, the alternative, and why. I need to be able
  to explain every design decision myself.
- Ask me before installing anything unusual, deleting files, or touching anything outside this folder.
