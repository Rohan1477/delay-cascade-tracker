"""Every tunable value in the project, in one place.

DECISIONS.md explains why each value was chosen.
"""

from pathlib import Path

# --- Data -------------------------------------------------------------------
YEAR = 2024
MONTH = 4
CARRIER = "DL"  # Delta mainline only; Delta Connection reports under other codes

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "raw"
DB_PATH = ROOT_DIR / "data" / "cascades.db"
AIRPORT_TIMEZONES_CSV = Path(__file__).resolve().parent / "airport_timezones.csv"
SCHEMA_SQL = Path(__file__).resolve().parent / "schema.sql"

BTS_FILENAME = (
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)
BTS_URL = "https://transtats.bts.gov/PREZIP/" + BTS_FILENAME
# The same file as saved by the Internet Archive, for when BTS is down. The number is the
# date and time of that copy, so it is only right for the month above.
ARCHIVE_URL = "https://web.archive.org/web/20260729063408id_/" + BTS_URL

# --- Cascades ---------------------------------------------------------------
# A leg counts as late at this many minutes or more.
DELAY_THRESHOLD_MIN = 15
# Late departures needed after the root leg, back to back.
MIN_DOWNSTREAM_LEGS = 2

# --- Chains -----------------------------------------------------------------
# Longer scheduled ground time than this breaks the chain: the aircraft may have
# flown an international leg that this domestic-only dataset does not include.
MAX_GROUND_MIN = 240
# Shorter scheduled ground time than this suggests an aircraft swap. The pair
# stays in the timeline but is left out of absorption figures and the model.
MIN_GROUND_MIN = 20

# --- Model ------------------------------------------------------------------
# Fit only where the incoming flight arrived at least this late.
MODEL_MIN_INCOMING_DELAY_MIN = DELAY_THRESHOLD_MIN
# Fit only this range of scheduled ground time, which covers most late arrivals. On longer
# stops the whole delay is often absorbed already, so extra time stops helping.
MODEL_GROUND_RANGE_MIN = (40, 90)
# The link with ground time is also given separately for these parts of the range.
MODEL_PARTS_MIN = ((40, 70), (70, 90))
# Where to split ground time when checking whether a straight line fits.
MODEL_GROUND_BINS_MIN = (40, 50, 60, 70, 80, 90)
# Scheduled local departure hour, in four blocks: before 10:00, 10-13, 14-17, 18 onwards.
HOUR_BLOCK_STARTS = (10, 14, 18)
MIN_TRAINING_TURNS = 100
# The last days of the month are held out as the test split.
TEST_DAYS = 7
BOOTSTRAP_SAMPLES = 500
INTERVAL_LEVEL = 0.95
RANDOM_SEED = 0

# --- Reporting --------------------------------------------------------------
HUBS = ("ATL", "BOS", "DTW", "JFK", "LAX", "LGA", "MSP", "SEA", "SLC")
