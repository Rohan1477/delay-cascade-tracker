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

- **Cascades are uncommon, but they account for a third of late departures.** There were 1,275 in the
  month, on 6% of aircraft-days. Their legs account for 33% of all departures that were 15 or more
  minutes late. Most are short: 68% have just two flights after the first.
- **Some start after the aircraft leaves the gate.** In 23% of cascades the first leg left on time, or
  less than 15 minutes late, and then arrived late.
- **Most stops shrink a delay, but not by much.** When an aircraft arrived 15 or more minutes late, its
  next departure was less late 74% of the time. The typical stop absorbed 9 minutes.
- **More ground time goes with more recovery.** Between 40 and 90 minutes of scheduled ground time, each
  extra 10 minutes was associated with 5.5 more minutes of delay absorbed (95% interval 4.1 to 6.9).

That last figure is an average over an uneven link: about 3.1 minutes for stops of 40 to 70 minutes, and
8.7 for stops of 70 to 90. The range holds 80% of the late arrivals that could be compared with a next
departure, which is 48% of all late arrivals. The rest of them were mostly an aircraft's last flight of
the day.

Delay absorbed after a late arrival, by airport, in minutes:

| Airport | Stops | Typical stop (median) | Average |
|---|---|---|---|
| MSP | 368 | 18 | 20.1 |
| ATL | 1,665 | 15 | 17.3 |
| SEA | 203 | 13 | 17.1 |
| SLC | 357 | 16 | 16.2 |
| LAX | 274 | 11 | 15.5 |
| DTW | 382 | 14 | 13.4 |
| BOS | 213 | 5 | 3.8 |
| JFK | 208 | 3 | 3.4 |
| LGA | 218 | 4 | -3.4 |
| All others | 3,824 | 6 | 1.7 |

A few very long delays move the averages a lot. The averages for BOS, JFK and LGA are not clearly
different from zero. None of these figures are adjusted for ground time, weather or time of day.

### How good is the model?

It describes the link with ground time, but it is not a good predictor. On the last week of the month,
which it never saw during fitting, **a simple guess did better**:

| Method | Average error |
|---|---|
| Guess the incoming delay minus 6 minutes, the typical amount absorbed | 10.6 min |
| The model | 12.1 min |
| Guess that the next delay equals the incoming delay | 12.3 min |
| Guess the average delay | 36.5 min |

The model is a least-squares regression, so a few delays of many hours pull it away from the typical
stop. It predicted delays 3.6 minutes too long on average that week. A median regression would resist
that, and is the first thing I would try next.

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
can also put the zip in `data/raw/` yourself.

**It is not deployed yet.** [deploy/AWS.md](deploy/AWS.md) has the steps for AWS Lambda. The package has
been tested in AWS's own Lambda image on a local machine, but not in an AWS account.

## How it works

```
BTS zip -> clean -> UTC times -> chains -> cascades + model -> SQLite -> API -> web page
```

1. **Clean.** Keep Delta's own flights. Drop 117 cancelled and 126 diverted ones. No remaining row
   lacked a tail number.
2. **Convert times.** The file gives local clock times, so each is converted to UTC before flights are
   put in order. As a check, the time between departure and arrival matches the file's own elapsed times
   on all but 1 of the 82,569 flights, which is a minute out.
3. **Build chains.** Order each aircraft's legs for the day. Break the chain if the next leg leaves from
   a different airport, after more than 240 scheduled minutes on the ground, or after a flight filed
   under another date.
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
- **Diverted and cancelled flights are left out.** A cascade that began with a diversion is missing its
  first leg.
- **Missing tail numbers.** Some months of this data have rows without one, and those flights cannot be
  traced. This month had none among the flights kept.

**The method**
- **A cascade is a pattern, not proof of cause.** Several late departures in a row can share a cause,
  such as a storm, without one causing the next.
- **The ground-time result is an association.** Flights with longer stops may differ in other ways. The
  interval covers random variation, not the choice of method. Other reasonable choices, such as a
  slightly different range or treating each small airport separately, gave 4.7 to 6.7.
- **Evening cascades are undercounted.** A cascade needs two more legs that day, and delays are not
  followed overnight.
- **Airlines already report "late aircraft" as a delay cause.** What this tool adds is tracing the whole
  chain for each aircraft.

These findings describe public data. They make no claim about Delta's internal systems and no
recommendation about how Delta should schedule.

## How it was built

I wrote the [spec](SPEC.md), chose between the main options and approved the [plan](PLAN.md) before any
code was written. Claude Code wrote the code and tests. It worked in three parallel parts (pipeline, API
and page) against a fixed database schema and 14 invented flights, whose answers were worked out before
the pipeline existed. The pipeline has to reproduce those answers from raw input.

A separate Claude review then rebuilt the results from the raw file. It found one false cascade, and
claims in an earlier draft of this README that were too strong. Both are fixed.

Other things changed along the way, all logged in [DECISIONS.md](DECISIONS.md):

- The data month, because of the BTS outage.
- The chain rule. The spec's airport check alone would miss hidden international trips.
- The cascade rule. It now ends at a probable aircraft swap, because swaps were filling the top of the
  daily list with delays the aircraft had not passed on.
- The model's range. A straight line did not fit long stops, so the headline covers 40 to 90 minutes.
  The line is still a rough fit within that range.

## What I would do next

1. Try a median regression. On the training days it had a smaller error than both the current model and
   the best simple guess.
2. Load a full recent year, to see seasons and to test whether the ground-time result holds.
3. Add weather, to separate delays an aircraft carried from delays that a storm caused everywhere.
4. Follow aircraft overnight, to see how often a late night becomes a late morning.
