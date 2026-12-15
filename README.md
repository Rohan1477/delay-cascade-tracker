# Delay Cascade Tracker

When a Delta aircraft runs late in the morning, what happens to its later flights? This tool follows
each aircraft through its day and shows where a delay grew, where it shrank, and how far it spread.

It uses public US Department of Transportation data for April 2024: 82,569 flights by 892 aircraft.
It is an independent project, not affiliated with Delta Air Lines. **It was built with Claude Code**;
[how that worked](#how-it-was-built) is described below.

## What the data shows

![One aircraft's day, leg by leg, beside the ranked list of cascades](docs/screenshot.png)

A *cascade* is one late leg followed by at least two more departures in a row, on the same aircraft,
that are each 15 or more minutes late.

- **Cascades are uncommon but long-lasting.** There were 1,276 in the month, on 6% of aircraft-days.
  Their legs account for 33% of all departures that were 15 or more minutes late.
- **Some start after the aircraft leaves the gate.** In 23% of cascades the first leg left on time, or less than
  15 minutes late, and then arrived late.
- **Most stops shrink a delay, but not by much.** When an aircraft arrived 15 or more minutes late,
  its next departure was less late 74% of the time. The average late arrival was 54 minutes, and the
  average amount absorbed was 8.
- **More ground time goes with more recovery.** Between 40 and 90 minutes of scheduled ground time,
  each extra 10 minutes was associated with 5.5 more minutes of delay absorbed (95% interval 4.7 to
  6.6). That range covers 80% of late arrivals.

Average minutes absorbed after a late arrival also varied by airport:

| MSP | SEA | ATL | SLC | LAX | DTW | BOS | JFK | LGA | All others |
|---|---|---|---|---|---|---|---|---|---|
| 20.1 | 17.1 | 16.8 | 16.2 | 15.5 | 13.4 | 3.8 | 3.4 | -3.4 | 1.7 |

A negative number means delays grew on average. These are plain averages, not adjusted for ground time,
weather or time of day.

### How good is the model?

It describes the link with ground time, but it is not a good predictor. On the last week of the month,
which it never saw during fitting:

| Method | Average error |
|---|---|
| The model | 12.1 min |
| Guess that the next delay equals the incoming delay | 12.3 min |
| Guess the average delay | 36.5 min |

So it is only slightly better than the simple guess. It also predicted delays 3 to 4 minutes too long
across most of that week.

## Run it

You need Python 3.12.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pipeline          # download, clean, build, write data/cascades.db
.venv/bin/uvicorn api.main:app        # then open http://127.0.0.1:8000
.venv/bin/pytest                      # tests
```

The pipeline downloads a 28 MB file from BTS, or from the Internet Archive's copy if BTS is down. You
can also put the zip in `data/raw/` yourself. To deploy it, see [deploy/AWS.md](deploy/AWS.md).

## How it works

```
BTS zip -> clean -> UTC times -> chains -> cascades + model -> SQLite -> API -> web page
```

1. **Clean.** Keep Delta's own flights. Drop 117 cancelled and 126 diverted ones. No remaining row
   lacked a tail number.
2. **Convert times.** The file gives local clock times, so each is converted to UTC before flights are
   put in order. All 82,569 results match the actual clock times in the file.
3. **Build chains.** Order each aircraft's legs for the day. Break the chain if the next leg leaves from
   a different airport, or after more than 240 scheduled minutes on the ground.
4. **Find cascades and fit the model.** The model is a linear regression of the next departure delay on
   incoming delay, scheduled ground time, airport and time of day.

The API is four read-only endpoints: `/health`, `/cascades?date=`, `/chain?tail=&date=` and `/summary`.
The page is plain HTML and JavaScript. [DECISIONS.md](DECISIONS.md) gives the reason for each choice,
and every threshold is in `pipeline/config.py`.

## Limitations

**The data**
- **It is one month, and not a recent one.** The plan was to use the latest month, but the BTS download
  site was down when this was built. April 2024 was the newest complete month found in the Internet
  Archive. One month cannot show seasonal patterns.
- **Delta mainline only.** Delta Connection flights are reported under the regional carriers' codes.
- **Domestic flights only.** An aircraft that flew abroad and back between two domestic legs looks as if
  it was parked. The 240-minute limit catches many of these, but it also cuts some real long waits.
- **Aircraft swaps.** The data shows the result of a swap, not the decision behind it. 838 pairs of legs
  had under 20 minutes of scheduled ground time, which suggests a swap. They are left out of the
  absorption figures and the model, and a cascade ends there. Swaps with more time than that are missed.
- **Missing tail numbers.** Some months of this data have rows without one, and those flights cannot be
  traced. This month had none among the flights kept.

**The method**
- **A cascade is a pattern, not proof of cause.** Several late departures in a row can share a cause,
  such as a storm, without one causing the next.
- **The ground-time result is an association.** Flights with longer stops may differ in other ways. The
  interval covers day-to-day variation, not the choice of a straight line.
- **Evening cascades are undercounted.** A cascade needs two more legs that day, and delays are not
  followed overnight.
- **Airlines already report "late aircraft" as a delay cause.** What this tool adds is tracing the whole
  chain for each aircraft.

These findings describe public data. They make no claim about Delta's internal systems and no
recommendation about how Delta should schedule.

## How it was built

I wrote the [spec](SPEC.md), chose between the main options and approved the [plan](PLAN.md) before any
code was written. Claude Code wrote the code and tests. It worked in three parallel parts (pipeline, API
and page) against a fixed database schema and a small set of flights with answers worked out by hand.
The pipeline has to reproduce those answers from raw input.

Four things changed along the way, all logged in [DECISIONS.md](DECISIONS.md):

- The data month, because of the BTS outage.
- The chain rule. The spec's airport check alone would miss hidden international trips.
- The cascade rule. It now ends at a probable aircraft swap, because swaps were filling the top of the
  daily list with delays the aircraft had not passed on.
- The model's range. A straight line did not fit long stops, so the headline covers 40 to 90 minutes.

## What I would do next

1. Load a full recent year, to see seasons and to test whether the ground-time result holds.
2. Add weather, to separate delays an aircraft carried from delays that a storm caused everywhere.
3. Follow aircraft overnight, to see how often a late night becomes a late morning.
