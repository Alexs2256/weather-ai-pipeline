"""Plain-English weather alerts.

Gemini turns a sentence into an AlertRule. It does not check the weather.
"""

import logging
import os
import sys
from datetime import datetime, timedelta, timezone
import psycopg2
from typing import Literal, Optional
from dotenv import load_dotenv
from google.cloud import bigquery
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from plugins.weather_pipeline.settings import BASE_DIR, settings
from plugins.weather_pipeline.telegram import send_telegram
from plugins.weather_pipeline.weather_prediction import CITY_TIMEZONES, MODEL_FALLBACKS, MS_TO_MPH

logger = logging.getLogger(__name__)

"""Saves the alert rule to the database."""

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


class AlertRule(BaseModel):
    # False when the request can't be handled, with the reason why.
    supported: bool
    reason: Optional[str] = None

    label: Optional[str] = None
    city: Optional[Literal["London", "New York", "Tokyo", "Berlin", "Athens", "Cairo", "Nuuk"]] = None

    # None means the user did not ask for this condition.
    min_temp_c: Optional[float] = None
    max_temp_c: Optional[float] = None
    min_temp_f: Optional[float] = None
    max_temp_f: Optional[float] = None
    max_wind_mph: Optional[float] = None
    max_humidity: Optional[int] = None
    max_days_ahead: Optional[int] = Field(
        ..., description="Forecasts only. Days from today: 0 is today, 1 is tomorrow."
    )
    start_time: Optional[int] = Field(
        ..., description="Forecasts only. First hour wanted, 0 to 23."
    )
    end_time: Optional[int] = Field(
        ..., description="Forecasts only. Last hour wanted. Same as start_time for an exact time."
    )
    hours_ahead: Optional[int] = Field(
        ..., description="Forecasts only. Set for requests like 'in 3 hours', otherwise null."
    )
    must_be_dry: bool = False
    is_forecast: bool = False
    last_matched: bool = False


SYSTEM_INSTRUCTION = (
    "You turn a request for a weather alert into a rule. "
    "Only set the conditions the user asked for. "
    "Supported cities are London, New York, Tokyo, Berlin, Athens, Cairo and Nuuk. "
    "If the request can't be handled, set supported to false and give the reason. "
    "Set is_forecast to true when the user asks about a future time, such as 'tomorrow' or 'on Friday'. "
    "When it is true, always set max_days_ahead (0 is today, 1 is tomorrow) "
    "and start_time/end_time (hours 0 to 23). For an exact time, set both to it. "
    "Morning is 6 to 11, afternoon 12 to 17, evening 18 to 21. "
    "If no time is given, use 7 and 21. "
    "The exception is a time relative to now, such as 'in 3 hours': set is_forecast to true and "
    "hours_ahead, and leave max_days_ahead, start_time and end_time null."

    """
    Request: "Tell me when it's not raining and warm out in London"
    Rule: {"supported": true, "city": "London", "min_temp_c": 13, "must_be_dry": true}

    Request: "Tell me when it's not raining and warm out in NYC"
    Rule: {"supported": true, "city": "New York", "min_temp_c": 13, "must_be_dry": true}

    Request: "Tell me when it's not windy and warm out in NYC"
    Rule: {"supported": true, "city": "New York", "min_temp_c": 13, "must_be_dry": true, "max_wind_mph": 15}

    Request: "Tell me when it's not too hot for a run in Athens"
    Rule: {"supported": true, "city": "Athens", "max_temp_c": 22, "must_be_dry": true, "max_wind_mph": 15}

    Request: "Let me know if it'll be sunny in Paris tomorrow"
    Rule: {"supported": false, "reason": "Paris isn't supported"}

    Request: "Let me know what the weather will be like in New York tomorrow morning in New York"
    Rule: {"supported": true, "city": "New York", "is_forecast": true, "max_days_ahead": 1, "start_time": 6, "end_time": 11}

    Request: "What will London be like in 3 hours?"
    Rule: {"supported": true, "city": "London", "is_forecast": true, "hours_ahead": 3}

    Request: "Can you notify me when the forecast in New York will be nice enough for a run tomorrow morning?"
    Rule: {"supported": true, "city": "New York", "is_forecast": true, "max_days_ahead": 1, "start_time": 6, "end_time": 11, "min_temp_c": 13, "must_be_dry": true, "max_wind_mph": 15}
    """
)


def validate_alert_rule(rule: AlertRule) -> AlertRule:
    """Checks Gemini's answer before it is trusted."""
    if not rule.supported:
        return rule

    # A forecast needs either hours from now, or a day with its hours.
    # Without them, the forecast query would silently return nothing.
    if rule.is_forecast and rule.hours_ahead is None and (rule.max_days_ahead is None or rule.start_time is None or rule.end_time is None):
        rule.supported = False
        rule.reason = "Please give a day and time, such as tomorrow at 9am"
        return rule

    if rule.city not in ["London", "New York", "Tokyo", "Berlin", "Athens", "Cairo", "Nuuk"]:
        rule.supported = False
        rule.reason = f"Unsupported city: {rule.city}"
    # A forecast question does not need conditions.
    if not rule.is_forecast and rule.min_temp_c is None and rule.max_temp_c is None and rule.max_wind_mph is None and rule.max_humidity is None and not rule.must_be_dry:
        rule.supported = False
        rule.reason = "No conditions specified"
    if rule.min_temp_c is not None and rule.max_temp_c is not None and rule.min_temp_c > rule.max_temp_c:
        rule.supported = False
        rule.reason = f"min_temp_c {rule.min_temp_c} is greater than max_temp_c {rule.max_temp_c}"
    if rule.max_humidity is not None and (rule.max_humidity < 0 or rule.max_humidity > 100):
        rule.supported = False
        rule.reason = f"max_humidity {rule.max_humidity} is out of range [0, 100]"

    return rule


def parse_alert_rule(text: str) -> AlertRule:
    """Sends the user's sentence to Gemini and returns a validated rule."""
    if not text or not text.strip():
        raise ValueError("Alert text is empty")

    client = genai.Client(api_key=settings.gemini_key)
    model_name = MODEL_FALLBACKS[0]

    # TODO: add retries and model fallback, like transform_weather_with_gemini.
    response = client.models.generate_content(
        model=model_name,
        contents=text,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=AlertRule,
            system_instruction=SYSTEM_INSTRUCTION,
        ),
    )

    rule = AlertRule.model_validate_json(response.text)
    return validate_alert_rule(rule)

def create_alert_tables(conn):
    """Creates the alert tables in the database if they don't exist."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS alert_rules (
                    id SERIAL PRIMARY KEY,
                    city VARCHAR(100),
                    min_temp_c FLOAT,
                    max_temp_c FLOAT,
                    max_wind_mph FLOAT,
                    max_humidity INT,
                    must_be_dry BOOLEAN,
                    last_matched BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # CREATE TABLE skips a table that already exists, so add the column here.
            cursor.execute("""
                ALTER TABLE alert_rules
                    ADD COLUMN IF NOT EXISTS last_matched BOOLEAN DEFAULT FALSE
            """)
            cursor.execute(
                """CREATE TABLE IF NOT EXISTS alert_notifications (
                    id                SERIAL PRIMARY KEY,
                    rule_id           INT REFERENCES alert_rules(id),
                    reading_timestamp TIMESTAMP,
                    message           TEXT,
                    sent_at           TIMESTAMP DEFAULT NOW(),
                    UNIQUE (rule_id, reading_timestamp)    -- never send the same alert twice
                )"""
            )

def save_alert_rule(rule: AlertRule):
    """Saves the alert rule to the database and returns its ID."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO alert_rules (city, min_temp_c, max_temp_c, max_wind_mph, max_humidity, must_be_dry, last_matched)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                rule.city,
                rule.min_temp_c,
                rule.max_temp_c,
                rule.max_wind_mph,
                rule.max_humidity,
                rule.must_be_dry,
                rule.last_matched
            ))
            alert_id = cursor.fetchone()[0]

            return alert_id
            
def find_alert_matches():
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
            WITH latest_readings AS (
            SELECT DISTINCT ON (city) city, temperature, humidity, wind_speed, main, timestamp
            FROM all_city_weather_data
            ORDER BY city, timestamp DESC 
             )
            
            SELECT a.id, l.city, l.temperature, l.humidity, l.wind_speed, l.timestamp, a.last_matched
            FROM alert_rules a JOIN latest_readings l ON a.city = l.city
            WHERE (a.min_temp_c IS NULL OR l.temperature >= a.min_temp_c)
            AND (a.max_temp_c IS NULL OR l.temperature <= a.max_temp_c)
            AND (a.max_wind_mph IS NULL OR l.wind_speed * 2.23694 <= a.max_wind_mph)
            AND (a.max_humidity IS NULL OR l.humidity <= a.max_humidity)
            AND (NOT a.must_be_dry OR l.main NOT IN ('Rain', 'Drizzle', 'Snow', 'Thunderstorm'))
            """)
            
            return cursor.fetchall()
        
def check_alerts():
    """Sends a message for each rule that has just started matching."""   
    matches = find_alert_matches()
    # Reading times are stored in UTC without a timezone label.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    matched_ids = []

    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            for i in range(len(matches)):
                print(matches[i])
                rule_id, city, temperature, humidity, wind_speed, reading_time, last_matched = matches[i]
                matched_ids.append(rule_id)

                is_stale = now - reading_time > timedelta(hours=3)
                if last_matched or is_stale:
                    continue

                if city == 'New York':
                    metric_scale = "°F"
                    temperature = round((temperature * 1.8) + 32, 1)  # Convert Celsius to Fahrenheit
                else:
                    metric_scale = "°C"

                message = (
                    f"Weather alert for {city}: {temperature}{metric_scale}, "
                    f"humidity {humidity}%, wind {wind_speed * MS_TO_MPH:.1f} mph"
                )
                cursor.execute("""
                    INSERT INTO alert_notifications (rule_id, reading_timestamp, message)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (rule_id, reading_timestamp) DO NOTHING
                    RETURNING id
                """, (rule_id, reading_time, message))

                # No row comes back if this message was already recorded.
                new_row = cursor.fetchone()
                if new_row is not None:
                    was_sent = send_telegram(message)
                    if not was_sent:
                        # Forget it, so the next run tries again.
                        cursor.execute("DELETE FROM alert_notifications WHERE id = %s", (new_row[0],))
                        continue

                cursor.execute("UPDATE alert_rules SET last_matched = TRUE WHERE id = %s", (rule_id,))

            # Reset the rules that no longer match, so they can notify again.
            cursor.execute(
                "UPDATE alert_rules SET last_matched = FALSE WHERE NOT (id = ANY(%s::int[]))",
                (matched_ids,),
            )


def read_forecasts_from_bigquery(rule: AlertRule, credentials=None):
    """Returns the upcoming hourly forecast for one city, as a list of dicts."""
    # GCP_PROJECT_ID and GOOGLE_APPLICATION_CREDENTIALS come from .env.
    city, target_day, start_time, end_time = rule.city, rule.max_days_ahead, rule.start_time, rule.end_time
    load_dotenv(BASE_DIR / ".env")
    project_id = os.environ["GCP_PROJECT_ID"]
    client = bigquery.Client(project=project_id, credentials=credentials)

    time_zone = CITY_TIMEZONES[city]

    # Pick the time filter: hours from now, or a day and a range of hours.
    if rule.hours_ahead is not None:
        where_date_filter = """
        AND target_time = TIMESTAMP_TRUNC(
            TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL @hours_ahead HOUR), HOUR)"""
    else:
        where_date_filter = """
        AND DATE_ADD(CURRENT_DATE(@time_zone), INTERVAL @target_day DAY) = DATE(target_time, @time_zone)
        AND EXTRACT(HOUR FROM DATETIME(target_time, @time_zone)) >= @start_time
        AND EXTRACT(HOUR FROM DATETIME(target_time, @time_zone)) <= @end_time"""

    query = f"""
        SELECT city, DATETIME(target_time, @time_zone) as target_time, temperature, humidity, wind_speed, precipitation_mm
        FROM `{project_id}.weather_raw.live_forecasts`
        WHERE city = @city {where_date_filter}
        ORDER BY target_time
    """

    job_config = bigquery.QueryJobConfig(
    query_parameters=[
        bigquery.ScalarQueryParameter("city", "STRING", city),
        bigquery.ScalarQueryParameter("time_zone", "STRING", time_zone),
        bigquery.ScalarQueryParameter("target_day", "INT64", target_day),
        bigquery.ScalarQueryParameter("start_time", "INT64", start_time),
        bigquery.ScalarQueryParameter("end_time", "INT64", end_time),
        bigquery.ScalarQueryParameter("hours_ahead", "INT64", rule.hours_ahead),
    ]
    )

    forecasts = []
    for row in client.query(query, job_config=job_config).result():
        row = dict(row)
        if city == 'New York':
            row['temperature'] =(row['temperature'] * 1.8) + 32
        forecasts.append(row)
    return forecasts

def interpret_forecast(forecast_data, text: str):
    SYSTEM_INSTRUCTION_FORECAST = (
        "You will be given a user's request and hourly forecast data for one city. "
        "Answer the request using only that data. "
        "The times are local to the city, and wind_speed is in m/s; report wind in mph. "
        "Temperatures are in Fahrenheit for New York and Celsius for other cities. "
        "The data has the rain amount (precipitation_mm), not the chance of rain. "
        "Mention hazards such as heavy rain, extreme temperatures or strong winds only if the data shows them. "
        "If the user asks about an activity, say whether conditions are good, acceptable or poor for it, and why. "
        "Do not give activity advice the user did not ask for. "
        "If there is no forecast data, say the forecast is not available. "
        "Keep the answer under 100 words, in plain text without Markdown."
    )

    client = genai.Client(api_key=settings.gemini_key)
    model_name = MODEL_FALLBACKS[0]
    
    response = client.models.generate_content(
        model=model_name,
        contents="User request: " + text + "\nForecast data: " + str(forecast_data),
        config=types.GenerateContentConfig(
        response_mime_type="text/plain",
        system_instruction=SYSTEM_INSTRUCTION_FORECAST,
          ),
        )

    return response.text
                
if __name__ == "__main__":
    create_alert_tables(None)

    if len(sys.argv) > 1:
        rule = parse_alert_rule(sys.argv[1])
        print(rule)
        if rule.supported and not rule.is_forecast:
            print("Saved rule", save_alert_rule(rule))
        elif rule.supported and rule.is_forecast:
            message = interpret_forecast(read_forecasts_from_bigquery(rule), sys.argv[1])
            print(message)
            if not send_telegram(message):
                logger.warning("The forecast could not be sent to Telegram")

    check_alerts()
