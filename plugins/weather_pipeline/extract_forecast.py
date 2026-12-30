"""Download live hourly weather forecasts from Open-Meteo.

No API key is needed. Open-Meteo data is CC BY 4.0, so credit it wherever
results are shown. Free use is non-commercial only.

Usage (from the project root):
    python plugins/weather_pipeline/extract_forecast.py

Writes one JSON object per line to data/live_forecasts.jsonl, replacing the
previous file.
"""

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from plugins.weather_pipeline.settings import settings
from plugins.weather_pipeline.extract import get_weather_data
import psycopg2

import requests

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_PATH = DATA_DIR / "live_forecasts.jsonl"

API_URL = "https://api.open-meteo.com/v1/forecast"
API_KEY = settings.api_key
FORECAST_DAYS = 9

DB_CONFIG = {
    "host": settings.db_host,
    "dbname": settings.db_name,
    "user": settings.db_user,
    "password": settings.db_password,
    "port": settings.db_port,
    # Updated to check for "neon" instead of "neon.tech"
    "sslmode": (
        "require" if "neon" in settings.db_host else "prefer"
    ),
}


CITIES = {
    "London": {"lat": 51.5074, "lon": -0.1278},
    "New York": {"lat": 40.7128, "lon": -74.0060},
    "Tokyo": {"lat": 35.6762, "lon": 139.6503},
    "Berlin": {"lat": 52.5200, "lon": 13.4050},
    "Athens": {"lat": 37.9838, "lon": 23.7275},
    "Cairo": {"lat": 30.0444, "lon": 31.2357},
    "Nuuk": {"lat": 64.1814, "lon": -51.6941},
}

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

def get_added_cities():
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
            SELECT city
            FROM Custom_Cities
        """)
            
            rows = cursor.fetchall()
            if rows:
                for city in rows:
                    if city[0] not in CITIES:
                        data = get_weather_data(city[0], API_KEY)
                        if not data:
                            continue
                        lat = data["coord"]["lat"]
                        lon = data["coord"]["lon"]
                        CITIES[city[0]] = {'lat': lat, 'lon': lon}
    return CITIES
                    

def fetch_live_forecast(city):
    """Return the raw API response for one city, retrying on errors."""
    params = {
        "latitude": CITIES[city]["lat"],
        "longitude": CITIES[city]["lon"],
        "hourly": ",".join(API_VARIABLES),
        "forecast_days": FORECAST_DAYS,
        "wind_speed_unit": "ms",  # readings store wind in m/s
        "timezone": "UTC",
        "models": "gfs_global",
    }

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = requests.get(API_URL, params=params, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as e:
            if attempt == MAX_ATTEMPTS:
                raise
            wait = 2 ** attempt
            logger.warning("%s attempt %d failed (%s), retrying in %ss", city, attempt, e, wait)
            time.sleep(wait)


def parse_response(city, data, now):
    """Turn one API response into one row per hour, leaving out past hours."""
    hourly = data["hourly"]
    times = hourly["time"]
    current_hour = now.strftime("%Y-%m-%dT%H:00")
    rows = []

    for i in range(len(times)):
        # Both are UTC text in the same format, so they compare in time order.
        if times[i] < current_hour:
            continue

        row = {
            "city": city,
            "target_time": times[i] + ":00+00:00",  # UTC, ISO 8601
        }

        has_value = False
        for v in range(len(API_VARIABLES)):
            value = hourly[API_VARIABLES[v]][i]
            row[COLUMNS[v]] = value

            if value is not None:
                has_value = True

        if has_value:
            rows.append(row)

    return rows


def extract_live_forecasts():
    """Fetch and parse the forecast for every city. Returns a list of dicts."""
    now = datetime.now(timezone.utc)
    all_rows = []
    
    cities = list(get_added_cities())

    for i in range(len(cities)):
        data = fetch_live_forecast(cities[i])
        rows = parse_response(cities[i], data, now)
        logger.info("%s: %d forecast rows", cities[i], len(rows))

        for j in range(len(rows)):
            all_rows.append(rows[j])

        time.sleep(1)  # be polite to a free API

    return all_rows


def write_jsonl(rows, path=OUTPUT_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for i in range(len(rows)):
            f.write(json.dumps(rows[i]) + "\n")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    rows = extract_live_forecasts()
    if len(rows) == 0:
        raise SystemExit("No forecast rows returned. Nothing was written.")
    write_jsonl(rows)
    logger.info("Wrote %d rows to %s", len(rows), OUTPUT_PATH)


if __name__ == "__main__":
    from plugins.weather_pipeline.export_bq import main as export_bq_main

    main()
    export_bq_main()
