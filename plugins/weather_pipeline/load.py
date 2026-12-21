import logging
import psycopg2
import pandas as pd
from pathlib import Path
from plugins.weather_pipeline.settings import settings

logger = logging.getLogger(__name__)

# 1. Dynamically find the project root
# Path(__file__) is this current file; .parent.parent moves up to the project folder
BASE_DIR = Path(__file__).resolve().parent.parent.parent
csv_path = BASE_DIR / "data" / "cleaned_df.csv"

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

def load_data_to_postgres(dataFrame):
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:       
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS all_city_weather_data (
                    city VARCHAR(100),
                    temperature FLOAT,
                    feels_like FLOAT,
                    temp_min FLOAT,
                    temp_max FLOAT,
                    humidity INT,
                    pressure INT,
                    wind_speed FLOAT,
                    main VARCHAR(100),
                    description VARCHAR(500),
                    clouds INT,
                    visibility INT,
                    timestamp TIMESTAMP,
                    PRIMARY KEY (city, timestamp) 
                    )
            """)

            cursor.execute("""
            ALTER TABLE IF EXISTS all_city_weather_data  
                ADD COLUMN IF NOT EXISTS main VARCHAR(100),
                ADD COLUMN IF NOT EXISTS clouds INT,
                ADD COLUMN IF NOT EXISTS visibility INT,
                ADD COLUMN IF NOT EXISTS feels_like FLOAT,
                ADD COLUMN IF NOT EXISTS temp_min FLOAT,
                ADD COLUMN IF NOT EXISTS temp_max FLOAT
            """)

            for i, record in dataFrame.iterrows():
                # pandas turns a missing number into NaN, which an INT column rejects.
                visibility = record['visibility']
                if pd.isna(visibility):
                    visibility = None

                cursor.execute("""
                    INSERT INTO all_city_weather_data (city, temperature, feels_like, temp_min, temp_max, humidity, pressure, wind_speed, main, description, clouds, visibility, timestamp)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (city, timestamp) DO NOTHING
                """, (
                    record['city'],
                    record['temperature'],
                    record['feels_like'],
                    record['temp_min'],
                    record['temp_max'],
                    record['humidity'],
                    record['pressure'],
                    record['wind_speed'],
                    record['main'],
                    record['description'],
                    record['clouds'],
                    visibility,
                    record['timestamp']
                ))

    conn.commit()
    logger.info("Data loaded successfully")


