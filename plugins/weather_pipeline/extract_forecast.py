"""Download archived weather forecasts from Open-Meteo's Previous Runs API.

For each city and each hour, the API can tell us what the forecast said
1 to 7 days *before* that hour (e.g. temperature_2m_previous_day3 is the
temperature predicted 3 days earlier). Comparing those values with the
readings we collected ourselves gives forecast accuracy by lead time.

No API key is needed. Open-Meteo data is CC BY 4.0, so credit it wherever
results are shown. Free use is non-commercial only.

Usage (the date range is set by START_DATE and END_DATE below):
    python plugins/weather_pipeline/extract_forecast.py

Writes one JSON object per line to data/forecast_history.jsonl.
"""

import json
import logging
import time
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_PATH = DATA_DIR / "forecast_history.jsonl"

# The production window of the readings (YYYY-MM-DD, UTC).
START_DATE = "2026-10-13"
END_DATE = "2026-11-19"

API_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

CITIES = {
    "London": {"lat": 51.5074, "lon": -0.1278},
    "New York": {"lat": 40.7128, "lon": -74.0060},
    "Tokyo": {"lat": 35.6762, "lon": 139.6503},
    "Berlin": {"lat": 52.5200, "lon": 13.4050},
}

# How many days before the target hour the forecast was made.
LEAD_DAYS = [1, 2, 3, 4, 5, 6, 7]

# Open-Meteo variable names and our column names. The two lists line up by
# index. Units are requested to match the readings table: degrees C, percent,
# hPa, m/s, mm.
API_VARIABLES = [
    "temperature_2m",
    "relative_humidity_2m",
    "pressure_msl",
    "wind_speed_10m",
    "precipitation",
]
COLUMNS = [
    "temperature",
    "humidity",
    "pressure",
    "wind_speed",
    "precipitation_mm",
]

MAX_ATTEMPTS = 3
TIMEOUT_SECONDS = 30

def build_params(city, start_date, end_date):
    hourly_names = []
    for v in API_VARIABLES:
        for d in LEAD_DAYS:
            hourly_names.append(v + "_previous_day" + str(d))

    params = {
    'latitude': CITIES[city]["lat"],
    'longitude': CITIES[city]["lon"],
    'start_date': start_date,
    'end_date': end_date,
    'hourly': ",".join(hourly_names),
    'wind_speed_unit': "ms",  # readings store wind in m/s
    'timezone': "UTC",
    # Pin one model. The API's default picks different models by city and
    # lead day, so errors could not be compared between them.
    'models': "gfs_global",
    }
   
    return params


def fetch_city(city, start_date, end_date):
    """Return the raw API response for one city, retrying on transient errors."""
    params = build_params(city, start_date, end_date)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = requests.get(API_URL, params=params, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            data = response.json()
            if data.get("error"):
                raise ValueError("Open-Meteo error: " + str(data.get("reason")))
            return data
        except (requests.RequestException, ValueError) as e:
            if attempt == MAX_ATTEMPTS:
                raise
            wait = 2 ** attempt
            logger.warning("%s attempt %d failed (%s), retrying in %ss", city, attempt, e, wait)
            time.sleep(wait)


def parse_response(city, data):
    """Turn one API response into one row per (target hour, lead day)."""

    hourly = data["hourly"]
    times = hourly["time"]
    rows = []

    for i in range(len(times)):
        for lead in LEAD_DAYS:
            row = {
            "city": city,
            "target_time": times[i] + ":00+00:00",  # UTC, ISO 8601
            "lead_days": lead
            }

            hasValue = False
            for v in range(len(API_VARIABLES)):
                key = API_VARIABLES[v] + "_previous_day" + str(lead)
                value = hourly[key][i]
                row[COLUMNS[v]] = value

                if value is not None:
                    hasValue = True

            # Skip lead times the model did not cover for this hour.
            if hasValue:
                rows.append(row)

    return rows


def extract_forecast_history(start_date, end_date):
    """Fetch and parse archived forecasts for every city. Returns a list of dicts."""
    all_rows = []

    for city in CITIES:
        data = fetch_city(city, start_date, end_date)
        rows = parse_response(city, data)
        logger.info("%s: %d forecast rows", city, len(rows))

        for row in rows:
            all_rows.append(row)

        time.sleep(1)  # be polite to a free API
        
    # Example row of the data being extraxted from the API:
    # {'city': 'London', 'target_time': '2026-10-13T00:00:00+00:00', 'lead_days': 1, 'temperature': 15.9, 
    # 'humidity': 91, 'pressure': 1014.7, 'wind_speed': 3.3, 'precipitation_mm': 0.0}

    return all_rows


def write_jsonl(rows, path=OUTPUT_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for i in range(len(rows)):
            f.write(json.dumps(rows[i]) + "\n")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    rows = extract_forecast_history(START_DATE, END_DATE)
    if len(rows) == 0:
        raise SystemExit("No forecast rows returned. Nothing was written.")
    write_jsonl(rows)
    logger.info("Wrote %d rows to %s", len(rows), OUTPUT_PATH)

if __name__ == "__main__":
    main()
