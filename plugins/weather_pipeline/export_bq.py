"""Load the live forecast file into BigQuery.

Usage (from the project root):
    python plugins/weather_pipeline/export_bq.py

Replaces weather_raw.live_forecasts with data/live_forecasts.jsonl (written by
extract_forecast.py). The weather_raw dataset must already exist.
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import bigquery

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FORECAST_PATH = BASE_DIR / "data" / "live_forecasts.jsonl"

REQUIRED_ENV_VARS = [
    "GCP_PROJECT_ID",
    "GOOGLE_APPLICATION_CREDENTIALS",
]

# Not weather_raw.forecasts: that table holds the accuracy study's history.
TABLE_NAME = "weather_raw.live_forecasts"

SCHEMA = [
    bigquery.SchemaField("city", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("target_time", "TIMESTAMP", mode="REQUIRED"),
    bigquery.SchemaField("temperature", "FLOAT"),
    bigquery.SchemaField("humidity", "INTEGER"),
    bigquery.SchemaField("pressure", "FLOAT"),
    bigquery.SchemaField("wind_speed", "FLOAT"),
    bigquery.SchemaField("precipitation_mm", "FLOAT"),
]


def check_env():
    """Stop early, naming any missing variables (never their values)."""
    missing = []
    for i in range(len(REQUIRED_ENV_VARS)):
        if not os.getenv(REQUIRED_ENV_VARS[i]):
            missing.append(REQUIRED_ENV_VARS[i])

    if len(missing) > 0:
        sys.exit("Missing environment variables: " + ", ".join(missing))


def read_forecasts():
    """Return every row in the live forecast file as a list of dicts."""
    if not FORECAST_PATH.exists():
        sys.exit(str(FORECAST_PATH) + " not found. Run extract_forecast.py first.")

    rows = []
    with open(FORECAST_PATH, "r") as f:
        for line in f:
            clean_line = line.strip()
            if clean_line != "":
                rows.append(json.loads(clean_line))

    return rows


def main():
    load_dotenv(BASE_DIR / ".env")
    check_env()

    rows = read_forecasts()
    if len(rows) == 0:
        # Loading nothing with WRITE_TRUNCATE would wipe the existing table.
        sys.exit("Forecast file has no rows. Nothing was loaded.")

    client = bigquery.Client(project=os.environ["GCP_PROJECT_ID"])
    table_id = os.environ["GCP_PROJECT_ID"] + "." + TABLE_NAME

    job_config = bigquery.LoadJobConfig(
        schema=SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    job = client.load_table_from_json(rows, table_id, job_config=job_config)
    job.result()  # wait for the job to finish; raises if it failed

    print("Loaded", job.output_rows, "rows into", table_id)


if __name__ == "__main__":
    main()
