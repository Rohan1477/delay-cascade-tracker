# Delay Cascade Tracker: plan

## Context

`SPEC.md` asks for a small web tool that shows how a delay follows a Delta aircraft through its day, using public BTS data. The reader is an engineering hiring manager who will spend two minutes on the demo and five on the README. The repo is empty apart from the spec, so everything here is new.

**What approval does:** I save this file as `PLAN.md`, commit it, and start step 1. Commits go on the current `master` branch. Nothing is pushed and no AWS resources are created.

## Change since approval

The plan first used September 2026. The BTS download site went down, so the project uses April 2024, the newest complete month found in the Internet Archive's copies of the original BTS files. The README will say this plainly.

The model was also narrowed to 40 to 90 minutes of ground time, because step 6 showed a straight line does not fit longer stops. See decision 20 in `DECISIONS.md`.

## Decisions

**You chose**

| Topic | Decision |
|---|---|
| Data | April 2024. Use a local zip if present, otherwise try BTS, then the Internet Archive copy. |
| Cascade | Late legs must be back to back. The cascade ends at the first leg that departs less than 15 min late, or at a probable aircraft swap (decision 29, added in step 9). |
| Root | The first leg that departs *or* arrives at least 15 min late. |
| AWS | Lambda with a function URL, shipped as one zip with a read-only SQLite file. |

**I chose, because the spec leaves it open.** Object to any of these before approving.

1. **Hidden international flights.** This dataset covers domestic flights only. An aircraft that flies ATL–Cancun–ATL between two domestic legs looks as if it sat in Atlanta, and the spec's continuity check passes. I will also break the chain when scheduled ground time exceeds a limit, starting at 240 min, and check that limit against the real distribution. This also goes in the README limitations.
2. **Aircraft swaps.** Some pairs will show scheduled ground time that is negative or under 20 min, which suggests a swap. They stay in the timeline but are left out of the absorption figures and the model. I report how many.
3. **Operating day** is the file's `FlightDate`. Delays are not carried overnight.
4. **Actual times** are scheduled UTC time plus the reported delay, then checked against the file's `DepTime` and `ArrTime`. This avoids guessing the date for flights near midnight.
5. **Model data.** Fit only on pairs where the incoming flight arrived at least 15 min late, because an on-time arrival has no delay to absorb. Hold out the last 7 days rather than random rows, since flights on the same day share weather and congestion.
6. **Headline wording.** The result is an association, not proof that adding ground time causes the improvement. It comes with an uncertainty range.

## Layout

| Path | Contents |
|---|---|
| `pipeline/` | `config.py`, `download.py`, `clean.py`, `timezones.py`, `chains.py`, `cascades.py`, `model.py`, `schema.sql`, `airport_timezones.csv`, `__main__.py` |
| `api/` | `main.py` (endpoints, also serves the page), `lambda_handler.py` |
| `web/` | `index.html`, `app.js`, `style.css`; plain JavaScript, no build step |
| `tests/` | Hand-made fixtures with known answers, plus a small fixture database |
| `deploy/` | Script that builds the Lambda zip, and AWS instructions |
| `data/` | Raw zip and SQLite file, both ignored by git |

**SQLite tables:** `flights` (one row per leg, with chain ID and position), `turns` (one row per consecutive pair, with absorbed minutes and any exclusion reason), `cascades`, and `summary` (precomputed JSON: row counts, absorption by hub, cascade starts by hour, model results). The API only reads, so it needs neither pandas nor scikit-learn.

**Installs**, all in a project `.venv` on Python 3.12: pandas, scikit-learn, fastapi, uvicorn, mangum (runs FastAPI on Lambda), pytest, httpx, and airportsdata. The last is the only unusual one. I use it once to generate the airport timezone table, which is then committed. Step 10 also pulls AWS's public Lambda Docker image.

## Steps

A step is done when its tests pass. I commit after each one and log non-obvious choices in `DECISIONS.md` as I go.

**1. Project setup**
- [x] Create the folders, `.venv`, `requirements.txt`, `.gitignore` and `DECISIONS.md`
- [x] Put every threshold in `pipeline/config.py`
- Done when: `pytest` runs.

**2. Fix the schema and API responses**
- [x] Write `schema.sql` and an example JSON response for each endpoint
- [x] Build the fixture database that the API and page are developed against
- Done when: a test loads the fixture database and its answers match hand-worked ones.

*Steps 3–6 (pipeline), 7 (API) and 8 (page) then run in parallel, one subagent each.*

**3. Load and clean**
- [x] Use the local zip or try the URL; if blocked, print what to download and where to put it
- [x] Keep `DL` rows and the fields needed; drop cancelled, diverted and no-tail rows, counting each
- Done when: tests cover each drop reason, and the real file's counts add up to its total.

**4. Convert times to UTC**
- [x] Generate the airport timezone table; stop with an error if an airport is missing
- [x] Handle arrivals after midnight, `2400`, and westbound flights that land "before" they left
- Done when: those cases pass, and computed times match the file's actual times, with any mismatches counted.

**5. Chains, carry-over and cascades**
- [x] Order legs by actual UTC departure; break on an airport mismatch or ground time over the limit
- [x] Record incoming delay, scheduled ground time, next delay and minutes absorbed
- [x] Detect cascades using the rules above
- Done when: tests cover a clean chain, both kinds of break, delays of exactly 15 and 14 min, a root that is late only on arrival, and a run with too few downstream legs.

**6. Model**
- [x] Linear regression on incoming delay, scheduled ground time, airport and hour of day
- [x] Compare held-out error with two simple guesses: the average delay, and "next delay equals incoming delay"
- [x] Compute minutes absorbed per extra 10 min of ground time, with a range from resampling whole days
- [x] Check whether a straight line fits across ground times; if not, state the range where the headline holds
- Done when: a test recovers a known slope from synthetic data, and the error is reported even if the model loses to a simple guess.

**7. API**
- [x] Build `/health`, `/cascades`, `/chain` and `/summary`; include the available dates in `/summary` for the date picker
- [x] Return clear errors for a bad date, a date outside the month, or an unknown tail number
- Done when: endpoint tests pass against the fixture database.

**8. Web page**
- [x] Date picker, ranked cascade list, and a timeline of scheduled against actual times with the delay at each stop
- [x] Short summary with the headline result; readable states for loading, errors and no results
- [x] Open on a date with a strong example, so the demo works without any clicks
- Done when: it works in a real browser at desktop and phone widths with no console errors.

**9. Join it up on real data**
- [x] Run `python -m pipeline` end to end, then use the page with the real database
- [x] Trace three cascades by hand back to rows in the raw CSV
- Done when: all three match and the full test suite passes.

**10. AWS instructions (nothing is created)**
- [x] Write the script that builds the Lambda zip with Linux packages
- [x] Write the steps, including a concurrency limit, a budget alert, teardown, and expected cost from current AWS pricing
- Done when: the zip answers all four endpoints in AWS's Lambda image, run locally in Docker.

**11. README**
- [x] Cover the plan, what was built, results, limitations, next steps, and that it was built with Claude Code
- [x] Include every limitation in the spec, plus domestic-only coverage, a single month of data that is not recent, and that a run of late legs does not prove one caused the next
- Done when: every number in it matches the database.

**12. Independent review**
- [x] Have a fresh subagent check the code and README for bugs and overclaims
- [x] Fix what it finds, rerun the tests, and tell you about anything left open
- Done when: tests pass and no confirmed finding is left unfixed or unreported.

## Final check

1. From a clean checkout with the zip in place: install, run `python -m pipeline`, then `pytest`.
2. Start the API, open the page, pick a date, select a cascade and read its timeline.
3. Compare that timeline with the raw CSV rows for the same tail number and date.
4. Run the Lambda zip in Docker and repeat the four endpoint calls.
