"""Plain-English weather alerts.

Gemini turns a sentence into an AlertRule. It does not check the weather.
"""

import logging
import sys
from datetime import datetime, timedelta, timezone
import psycopg2
from typing import Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel

from plugins.weather_pipeline.settings import settings
from plugins.weather_pipeline.telegram import send_telegram
from plugins.weather_pipeline.weather_prediction import MODEL_FALLBACKS, MS_TO_MPH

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
    must_be_dry: bool = False


SYSTEM_INSTRUCTION = (
    "You turn a request for a weather alert into a rule. "
    "Only set the conditions the user asked for. "
    "Supported cities are London, New York, Tokyo, Berlin, Athens, Cairo and Nuuk. "
    "Only current weather is supported, not forecasts. "
    "If the request can't be handled, set supported to false and give the reason."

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
    Rule: {"supported": false, "reason": "Paris isn't supported, and forecasts aren't available"}
    """
)


def validate_alert_rule(rule: AlertRule) -> AlertRule:
    """Checks Gemini's answer before it is trusted."""
    if not rule.supported:
        return rule

    if rule.city not in ["London", "New York", "Tokyo", "Berlin", "Athens", "Cairo", "Nuuk"]:
        rule.supported = False
        rule.reason = f"Unsupported city: {rule.city}"
    if rule.min_temp_c is None and rule.max_temp_c is None and rule.max_wind_mph is None and rule.max_humidity is None and not rule.must_be_dry:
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
                INSERT INTO alert_rules (city, min_temp_c, max_temp_c, max_wind_mph, max_humidity, must_be_dry)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                rule.city,
                rule.min_temp_c,
                rule.max_temp_c,
                rule.max_wind_mph,
                rule.max_humidity,
                rule.must_be_dry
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


if __name__ == "__main__":
    create_alert_tables(None)

    if len(sys.argv) > 1:
        rule = parse_alert_rule(sys.argv[1])
        print(rule)
        if rule.supported:
            print("Saved rule", save_alert_rule(rule))

    check_alerts()
