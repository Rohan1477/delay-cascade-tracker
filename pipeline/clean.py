"""Read the BTS file and keep the flights that were actually flown and can be traced."""

import zipfile

import pandas as pd

from pipeline import config
from pipeline.errors import PipelineError

# BTS column -> our name. These become the fields of each flight.
FIELDS = {
    "FlightDate": "flight_date",
    "Tail_Number": "tail",
    "Flight_Number_Reporting_Airline": "flight_number",
    "Origin": "origin",
    "Dest": "dest",
    "CRSDepTime": "crs_dep_time",
    "DepTime": "dep_time",
    "DepDelay": "dep_delay",
    "CRSArrTime": "crs_arr_time",
    "ArrTime": "arr_time",
    "ArrDelay": "arr_delay",
    "CarrierDelay": "carrier_delay",
    "WeatherDelay": "weather_delay",
    "NASDelay": "nas_delay",
    "SecurityDelay": "security_delay",
    "LateAircraftDelay": "late_aircraft_delay",
    "CRSElapsedTime": "crs_elapsed_min",
    "ActualElapsedTime": "elapsed_min",
}
NEEDED_COLUMNS = ["Reporting_Airline", "Cancelled", "Diverted", *FIELDS]
TIME_COLUMNS = ["CRSDepTime", "DepTime", "DepDelay", "CRSArrTime", "ArrTime", "ArrDelay"]
MINUTE_FIELDS = [name for name in FIELDS.values() if name.endswith(("_delay", "_min"))]


def load_flights(zip_path) -> tuple[list[dict], dict]:
    """Return the usable flights and the count of rows kept and dropped."""
    rows = read_csv(zip_path)
    rows, counts = drop_unusable(rows)
    if rows.empty:
        raise PipelineError(f"{zip_path} has no usable {config.CARRIER} flights.")
    return to_flights(rows), counts


def read_csv(zip_path) -> pd.DataFrame:
    try:
        with zipfile.ZipFile(zip_path) as archive:
            csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if len(csv_names) != 1:
                raise PipelineError(f"Expected one CSV in {zip_path}, found {len(csv_names)}.")
            with archive.open(csv_names[0]) as file:
                # Everything as text, or "0005" would become the number 5.
                rows = pd.read_csv(file, dtype=str, usecols=lambda name: name in NEEDED_COLUMNS)
    except (OSError, zipfile.BadZipFile) as error:
        raise PipelineError(f"Could not read {zip_path} as a zip file: {error}")

    missing = [name for name in NEEDED_COLUMNS if name not in rows.columns]
    if missing:
        raise PipelineError(f"The CSV in {zip_path} has no column {', '.join(missing)}.")
    return rows


def drop_unusable(rows: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Keep our carrier and drop unusable rows, counting each row under its first problem."""
    counts = {"file_rows": len(rows)}
    rows = rows[rows["Reporting_Airline"] == config.CARRIER]
    counts["carrier_rows"] = len(rows)

    def drop(reason, find_bad):
        bad = find_bad(rows)
        counts["dropped_" + reason] = int(bad.sum())
        return rows[~bad]

    rows = drop("cancelled", lambda r: r["Cancelled"].astype(float) == 1)
    rows = drop("diverted", lambda r: r["Diverted"].astype(float) == 1)
    rows = drop("no_tail", lambda r: r["Tail_Number"].fillna("").str.strip() == "")
    rows = drop("missing_times", lambda r: r[TIME_COLUMNS].isna().any(axis=1))
    counts["kept"] = len(rows)
    return rows, counts


def to_flights(rows: pd.DataFrame) -> list[dict]:
    """One dict per flight, with our field names and delays as whole minutes."""
    flights = rows[list(FIELDS)].rename(columns=FIELDS).to_dict("records")
    for flight in flights:
        flight["tail"] = flight["tail"].strip()
        for name in MINUTE_FIELDS:
            value = flight[name]
            flight[name] = None if pd.isna(value) else round(float(value))
    return flights
