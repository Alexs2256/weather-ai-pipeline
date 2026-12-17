"""Copy weather readings from Neon Postgres into BigQuery (raw layer).

Usage:
    python plugins/weather_pipeline/export_bq.py --full
    python plugins/weather_pipeline/export_bq.py --forecasts

--full replaces weather_raw.readings with everything currently in Neon.
--forecasts replaces weather_raw.forecasts with data/forecast_history.jsonl
(written by extract_forecast.py). Both can be given in one run.
The weather_raw dataset must already exist.
"""

import argparse
import json
import os
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from google.cloud import bigquery

BASE_DIR = Path(__file__).resolve().parent.parent.parent

REQUIRED_ENV_VARS = [
    "NEON_RO_HOST",
    "NEON_RO_DB",
    "NEON_RO_USER",
    "NEON_RO_PASSWORD",
    "GCP_PROJECT_ID",
    "GOOGLE_APPLICATION_CREDENTIALS",
]

# The forecast export reads a local file, so it does not need the Neon login.
FORECAST_ENV_VARS = [
    "GCP_PROJECT_ID",
    "GOOGLE_APPLICATION_CREDENTIALS",
]

COLUMNS = [
    "city",
    "temperature",
    "humidity",
    "pressure",
    "wind_speed",
    "description",
    "timestamp",
]

# Written by extract_forecast.py: one JSON object per line.
FORECAST_PATH = BASE_DIR / "data" / "forecast_history.jsonl"

FORECAST_COLUMNS = [
    "city",
    "target_time",
    "lead_days",
    "temperature",
    "humidity",
    "pressure",
    "wind_speed",
    "precipitation_mm",
]

SCHEMA = [
    bigquery.SchemaField("city", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("temperature", "FLOAT"),
    bigquery.SchemaField("humidity", "INTEGER"),
    bigquery.SchemaField("pressure", "INTEGER"),
    bigquery.SchemaField("wind_speed", "FLOAT"),
    bigquery.SchemaField("description", "STRING"),
    bigquery.SchemaField("timestamp", "TIMESTAMP", mode="REQUIRED"),
]

# pressure is FLOAT here (forecast values have decimals, e.g. 1014.7).
FORECAST_SCHEMA = [
    bigquery.SchemaField("city", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("target_time", "TIMESTAMP", mode="REQUIRED"),
    bigquery.SchemaField("lead_days", "INTEGER", mode="REQUIRED"),
    bigquery.SchemaField("temperature", "FLOAT"),
    bigquery.SchemaField("humidity", "INTEGER"),
    bigquery.SchemaField("pressure", "FLOAT"),
    bigquery.SchemaField("wind_speed", "FLOAT"),
    bigquery.SchemaField("precipitation_mm", "FLOAT"),
]


def check_env(names):
    """Stop early, naming any missing variables (never their values)."""
    missing = []
    for name in names:
        if not os.getenv(name):
            missing.append(name)
    if missing:
        sys.exit(f"Missing environment variables: {', '.join(missing)}")

def as_utc(ts):
    """Neon stores UTC without a timezone label, so attach the label."""
    return ts.replace(tzinfo=timezone.utc)

def read_from_neon():
    """Return every reading as a list of dicts. Reads only."""
    with closing(
        psycopg2.connect(
            host=os.environ["NEON_RO_HOST"],
            dbname=os.environ["NEON_RO_DB"],
            user=os.environ["NEON_RO_USER"],
            password=os.environ["NEON_RO_PASSWORD"],
            sslmode="require",
        )
    ) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT {', '.join(COLUMNS)} FROM all_city_weather_data")
            dict = {}
            arr = []
            for row in cursor.fetchall():
                for i in range(len(COLUMNS)):
                    dict[COLUMNS[i]] = row[i]
                arr.append(dict.copy())
            return arr

def read_forecasts_from_file():
    """Return every archived forecast as a list of dicts. Reads only."""
    if not FORECAST_PATH.exists():
        sys.exit(f"{FORECAST_PATH} not found. Run extract_forecast.py first.")

    arr = []
    with open(FORECAST_PATH, "r") as f:
        for line in f:
            clean_line = line.strip()
            if clean_line == "":
                continue
            record = json.loads(clean_line)
            dict = {}
            for column in FORECAST_COLUMNS:
                # A missing key raises KeyError, so a bad file fails loudly.
                dict[column] = record[column]
            arr.append(dict)
    return arr

def print_stats(label, row_count, min_ts, max_ts):
    print(f"{label}: rows={row_count}, min={min_ts}, max={max_ts}")

def load_to_bigquery(client, table_id, rows):
    """Replace the table with the given rows using a load job."""
    json_rows = []
    for row in rows:
        # {"city": "London", "temp_c": 8.5, "humidity": 80, "source": "neon"}
        json_rows.append({**row, "timestamp": row["timestamp"].isoformat()})
        
    job_config = bigquery.LoadJobConfig(
        schema=SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    job = client.load_table_from_json(json_rows, table_id, job_config=job_config)
    job.result()  # wait for the job to finish; raises if it failed

def bigquery_stats(client, table_id):
    query = f"""
        SELECT COUNT(*) AS row_count,
               MIN(`timestamp`) AS min_ts,
               MAX(`timestamp`) AS max_ts
        FROM `{table_id}`
    """
    row = next(iter(client.query(query).result()))
    return row.row_count, row.min_ts, row.max_ts

def load_forecasts_to_bigquery(client, table_id, rows):
    """Replace the forecast table with the given rows using a load job."""
    # target_time is already an ISO 8601 string, so the rows are loaded as they are.
    job_config = bigquery.LoadJobConfig(
        schema=FORECAST_SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    job = client.load_table_from_json(rows, table_id, job_config=job_config)
    job.result()  # wait for the job to finish; raises if it failed

def forecast_stats(client, table_id):
    query = f"""
        SELECT COUNT(*) AS row_count,
               MIN(`target_time`) AS min_ts,
               MAX(`target_time`) AS max_ts
        FROM `{table_id}`
    """
    row = next(iter(client.query(query).result()))
    return row.row_count, row.min_ts, row.max_ts

def export_forecasts():
    load_dotenv(BASE_DIR / ".env")
    check_env(FORECAST_ENV_VARS)

    forecast_rows = read_forecasts_from_file()

    if len(forecast_rows) == 0:
        # Loading nothing with WRITE_TRUNCATE would wipe the existing table.
        sys.exit("Forecast file returned 0 rows. Nothing was loaded.")

    # target_time is a string in the file, but BigQuery returns datetimes,
    # so convert before comparing.
    min_ts = None
    max_ts = None
    for i in range(len(forecast_rows)):
        ts = datetime.fromisoformat(forecast_rows[i]["target_time"])
        if min_ts is None or ts < min_ts:
            min_ts = ts
        if max_ts is None or ts > max_ts:
            max_ts = ts
    source_count = len(forecast_rows)
    print_stats("Before load (forecast file)", source_count, min_ts, max_ts)

    client = bigquery.Client(project=os.environ["GCP_PROJECT_ID"])
    table_id = f"{os.environ['GCP_PROJECT_ID']}.weather_raw.forecasts"
    load_forecasts_to_bigquery(client, table_id, forecast_rows)

    target_count, target_min, target_max = forecast_stats(client, table_id)
    print_stats("After load (BigQuery)", target_count, target_min, target_max)

    if source_count != target_count or min_ts != target_min or max_ts != target_max:
        sys.exit("Mismatch between forecast file and BigQuery. Check the load.")
    print("Row count and timestamp range match.")


def export_full():
    load_dotenv(BASE_DIR / ".env")
    check_env(REQUIRED_ENV_VARS)

    rows = read_from_neon()

    if not rows:
        # Loading nothing with WRITE_TRUNCATE would wipe the existing table.
        sys.exit("Neon returned 0 rows. Nothing was loaded.")

    for row in rows:
        row["timestamp"] = as_utc(row["timestamp"])

    timestamps = [row["timestamp"] for row in rows]
    source_stats = (len(rows), min(timestamps), max(timestamps))
    print_stats("Before load (Neon)", *source_stats)

    client = bigquery.Client(project=os.environ["GCP_PROJECT_ID"])
    table_id = f"{os.environ['GCP_PROJECT_ID']}.weather_raw.readings"
    load_to_bigquery(client, table_id, rows)

    target_stats = bigquery_stats(client, table_id)
    print_stats("After load (BigQuery)", *target_stats)

    if source_stats != target_stats:
        sys.exit("Mismatch between Neon and BigQuery. Check the load.")
    print("Row count and timestamp range match.")


def main():
    parser = argparse.ArgumentParser(description="Export weather data to BigQuery.")
    parser.add_argument(
        "--full",
        action="store_true",
        help="replace weather_raw.readings with all rows from Neon",
    )
    parser.add_argument(
        "--forecasts",
        action="store_true",
        help="replace weather_raw.forecasts with the rows in data/forecast_history.jsonl",
    )
    args = parser.parse_args()
    if not args.full and not args.forecasts:
        parser.error("choose --full and/or --forecasts")
    if args.full:
        export_full()
    if args.forecasts:
        export_forecasts()


if __name__ == "__main__":
    main()
