"""Copy weather readings from Neon Postgres into BigQuery (raw layer).

Usage:
    python plugins/weather_pipeline/export_bq.py --full

--full replaces weather_raw.readings with everything currently in Neon.
The weather_raw dataset must already exist.
"""

import argparse
import os
import sys
from contextlib import closing
from datetime import timezone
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

COLUMNS = [
    "city",
    "temperature",
    "humidity",
    "pressure",
    "wind_speed",
    "description",
    "timestamp",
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


def check_env():
    """Stop early, naming any missing variables (never their values)."""
    missing = []
    for name in REQUIRED_ENV_VARS:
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

def export_full():
    load_dotenv(BASE_DIR / ".env")
    check_env()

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
    parser = argparse.ArgumentParser(description="Export Neon readings to BigQuery.")
    parser.add_argument(
        "--full",
        action="store_true",
        required=True,
        help="replace the BigQuery table with all rows from Neon",
    )
    parser.parse_args()
    export_full()


if __name__ == "__main__":
    main()
