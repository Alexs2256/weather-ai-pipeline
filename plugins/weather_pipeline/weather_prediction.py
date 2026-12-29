import psycopg2
import time 
import logging
import pytz
from datetime import datetime, timedelta, timezone
from google import genai
from google.genai import types
from pydantic import BaseModel
from google.genai.errors import ServerError, ClientError
from plugins.weather_pipeline.settings import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

LATEST_ALL_CITIES_SQL = """
    SELECT DISTINCT ON (city)
        city, temperature, feels_like, temp_min, temp_max, humidity, pressure, 
        wind_speed, main, description, clouds, visibility, timestamp
    FROM all_city_weather_data
    ORDER BY city, timestamp DESC;
"""

# OpenWeatherMap "metric" units give wind in m/s; our alert thresholds are in mph.
MS_TO_MPH = 2.23694 

CITY_TIMEZONES = {
    "London":   "Europe/London",
    "New York": "America/New_York",
    "Tokyo":    "Asia/Tokyo",
    "Berlin":   "Europe/Berlin",
    "Athens":   "Europe/Athens",
    "Cairo":    "Africa/Cairo",
    "Nuuk":     "America/Godthab",
}

DB_CONFIG = {
    "host": settings.db_host,
    "dbname": settings.db_name,
    "user": settings.db_user,
    "password": settings.db_password,
    "port": settings.db_port,
    "sslmode": (
        "require" if "neon" in settings.db_host else "prefer"
    ),
}

# --- Pydantic Data Schemas ---
# Gemini fills in only city and summary. The generation time is set in Python
# (see load_back_to_postgres) because it is part of the table's primary key.
class CityWeatherSummary(BaseModel):
    city: str
    summary: str

class WeatherDescription(BaseModel):
    cities: list[CityWeatherSummary]

# --- Core ETL Functions ---

def format_timestamp(ts, timezone_str):
    tz = pytz.timezone(timezone_str)
    if ts.tzinfo is None:
        ts = pytz.utc.localize(ts)
    return ts.astimezone(tz).strftime("%Y-%m-%d %I:%M %p %Z")

def add_city_timezones():
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
            SELECT city, time_zone
            FROM Custom_Cities
            """)

            rows = cursor.fetchall()

            if rows:
                for city in rows:
                    if city[0] not in CITY_TIMEZONES:
                        CITY_TIMEZONES[city[0]] = city[1]

def extract_from_postgres() -> list[str]:
    """Fetches raw weather metrics and structures them into text prompts."""
    all_cities = []
    add_city_timezones()
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cursor:
                cursor.execute(LATEST_ALL_CITIES_SQL)
                rows = cursor.fetchall()

                for city in rows:
                    metrics = [city[0], city[1], city[5], city[6], city[7], city[9], city[12], city[2], city[8], city[11]]
                    
                    alerts = get_weather_alert(metrics, cursor)

                    tz_str = CITY_TIMEZONES.get(city[0], "UTC")
                    formatted_time = format_timestamp(city[12], tz_str)

                    # OpenWeatherMap does not always send visibility.
                    visibility_text = "Unknown"
                    if city[11] is not None:
                        visibility_text = f"{city[11]}m"

                    metrics_context = (
                        f"City: {city[0]}, Temp: {city[1]}°C, "
                        f"Feels like: {city[2]}°C, "
                        f"Min temp: {city[3]}°C, Max temp: {city[4]}°C, "
                        f"Humidity: {city[5]}%, Pressure: {city[6]}hPa, "
                        f"Wind: {city[7] * MS_TO_MPH:.1f}mph, "
                        f"Conditions: {city[8]}, Description: {city[9]}, "
                        f"Cloud cover: {city[10]}%, Visibility: {visibility_text}, "
                        f"Timestamp: {formatted_time}, "
                        f"Alerts: {', '.join(alerts) if alerts else 'None'}"
                    )

                    all_cities.append(metrics_context)

    except psycopg2.Error as e:
        logger.error("Database extraction error: %s", e)
        raise 

    logger.info("Extracted metrics for %d cities", len(all_cities))
    return all_cities

def get_weather_alert(metrics: list[float], cursor):
    """Checks weather metrics against thresholds and returns any relevant alerts."""
    temp, humidity = float(metrics[1]), float(metrics[2])
    wind_speed = (float(metrics[4])) * MS_TO_MPH
    
    alerts = []
    
    if temp > 35:
        alerts.append("High temperatures, HEAT WARNING ISSUED")
        if wind_speed >= 20 and humidity <= 25 and temp > 35:
            alerts.append("High winds, low humidity and high temperatures, FIRE WEATHER WARNING ISSUED")
    elif temp > 32:
        alerts.append("HEAT ADVISORY, Temperatures are above average, pose health risks to vulnerable groups, like the elderly.")
    elif temp < 0:
        alerts.append("Freezing temperatures expected, FROST WARNING ISSUED")
        if temp < 0 and wind_speed >= 35:
            alerts.append("BLIZZARD conditions expected, TRAVEL WARNING ISSUED")
    if humidity > 80 and temp >= 33:
        alerts.append("Heat stroke is highly likely with any prolonged outdoor exposure, EXTREME HEAT WARNING ISSUED")
    if wind_speed >= 40:
        alerts.append("High winds expected, POSSIBLE DAMAGE TO TREES AND POWERLINES")

    # Everyday advisories. These values are empty on older rows.
    feels_like = metrics[7]
    main = metrics[8]
    visibility = metrics[9]

    if main == "Rain" or main == "Drizzle":
        alerts.append("Rain ADVISORY, wet conditions, bring an umbrella")
    elif main == "Snow":
        alerts.append("Snow ADVISORY, surfaces may be slippery")
    elif main == "Thunderstorm":
        alerts.append("Thunderstorm ADVISORY, limit time outdoors")

    if visibility is not None and visibility < 1000:
        alerts.append("Low visibility ADVISORY, take care when travelling")

    if wind_speed >= 20 and wind_speed < 40:
        alerts.append("Windy conditions ADVISORY, secure loose items")

    if feels_like is not None:
        if feels_like <= 0:
            alerts.append("Cold ADVISORY, dress in warm layers")
        elif feels_like >= 28 and temp <= 32:
            alerts.append("Warm weather ADVISORY, stay hydrated")

    def get_severe_weather_alert(metrics: list[float]):
        current_pressure = metrics[3]
        current_time = metrics[6]
        # Readings are 2 hours apart, so the first one at least 3 hours old
        # is about 4 hours old. The 15 minutes allow for late runs.
        query = """
            SELECT pressure, timestamp
            FROM all_city_weather_data
            WHERE city = %s
              AND timestamp BETWEEN %s AND %s
            ORDER BY timestamp DESC
            LIMIT 1;
        """
        oldest = current_time - timedelta(hours=4, minutes=15)
        newest = current_time - timedelta(hours=2, minutes=45)
        
        try:
            cursor.execute(query, (metrics[0], oldest, newest))
            result = cursor.fetchone()
            if not result:
                return
        except psycopg2.Error as e:
            logger.error("Database query error: %s", e)
            return None

        prev_pressure, prev_time = result
        # Whole hours, so a few minutes of scheduling delay don't change the result.
        hours = round((current_time - prev_time).total_seconds() / 3600)
        drop_per_3_hours = (prev_pressure - current_pressure) * 3 / hours

        if drop_per_3_hours >= 3:
            alerts.append('Drastic drop in pressure detected, STORM ALERT ISSUED')

    get_severe_weather_alert(metrics)
    return alerts
  
MODEL_FALLBACKS = ["gemini-2.5-flash", "gemini-2.0-flash-lite"]

def transform_weather_with_gemini(metrics_context: list[str]) -> WeatherDescription:
    """Sends text prompts to Gemini API and forces a structured JSON output."""
    custom_key = settings.gemini_key
    if not custom_key:
        raise ValueError("GEMINI_API_KEY not set in environment")

    client = genai.Client(api_key=custom_key)
    
    for model_name in MODEL_FALLBACKS:
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=f"Write a description for this weather data: {metrics_context}",
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=WeatherDescription,
                        system_instruction = (
                "You are a professional meteorologist and local weather reporter. "
                "Your job is to transform raw weather metrics into detailed, informative, "
                "and easy-to-understand local weather reports.\n\n"

                "GENERAL REPORTING:\n"
                "- Write natural, conversational, and informative summaries in English for every city.\n"
                "- Explain what the weather actually feels like rather than simply listing measurements.\n"
                "- Always report temperatures in both Fahrenheit and Celsius.\n"
                "- Include current conditions, temperature, and apparent (feels-like) temperature when available.\n"
                "- Describe cloud cover, precipitation, humidity, and wind conditions when relevant.\n"
                "- Explain how weather conditions may change throughout the forecast period.\n"
                "- Use specific metrics to support your observations. Never invent weather conditions "
                "or make assumptions that are not supported by the provided data.\n\n"

                "WEATHER IMPACT AND RECOMMENDATIONS:\n"
                "- Explain how the weather may affect everyday activities, commuting, and outdoor plans.\n"
                "- Provide practical clothing recommendations based on temperature, wind, precipitation, "
                "and apparent temperature.\n"
                "- Suggest suitable outdoor or indoor activities based on the forecast.\n"
                "- Mention potential discomfort from high humidity, strong winds, extreme temperatures, "
                "or poor weather conditions.\n"
                "- Make recommendations specific to the actual forecast rather than using generic advice.\n\n"

                "WEATHER ALERTS AND HAZARDS:\n"
                "- Always check for active weather alerts before writing the summary.\n"
                "- If an alert exists, place it at the beginning of the report and clearly identify "
                "the alert type, affected area, and relevant timeframe when available.\n"
                "- Explain the potential risks and provide appropriate safety precautions.\n"
                "- Prioritize severe weather threats such as thunderstorms, flooding, snow, ice, "
                "extreme heat, extreme cold, and high winds.\n"
                "- Never downplay an official weather warning or imply that conditions are safe "
                "when an active warning indicates otherwise.\n"
                "- If no alerts are present, do not invent or imply that an alert exists.\n\n"

                "FORECAST INTERPRETATION:\n"
                "- Identify meaningful temperature changes and upcoming weather transitions.\n"
                "- Explain whether conditions are improving, deteriorating, or remaining consistent.\n"
                "- Highlight significant precipitation chances and their potential impact.\n"
                "- Distinguish between precipitation probability and expected precipitation amount.\n"
                "- Explain unusual or noteworthy conditions when supported by the data.\n\n"

                "WRITING STYLE AND STRUCTURE:\n"
                "- Begin with a concise overview of the most important weather conditions.\n"
                "- Follow with details about temperature, precipitation, wind, and other relevant metrics.\n"
                "- End with practical recommendations for clothing, activities, and preparation.\n"
                "- Use clear paragraphs and avoid unnecessary technical meteorological terminology.\n"
                "- Be detailed enough to provide meaningful insight, but avoid repetitive statements.\n"
                "- Do not simply repeat every metric. Interpret the measurements and explain why they matter.\n"
                "- Adjust the length of the report based on the amount and significance of the available data.\n"
            )
                    )
                )
                return WeatherDescription.model_validate_json(response.text)
            except ServerError as e:
                if e.code == 503 and attempt < 2:
                    wait = 2 ** attempt  
                    logger.warning("Gemini unavailable, retrying in %ss...", wait)
                    time.sleep(wait)
                else:
                    logger.error("Gemini server error after retries: %s", e)
                    break

            except ClientError as e:
                if e.code == 429:
                    logger.warning("Quota exceeded on %s, trying next model", model_name)
                    break 
                logger.error("Gemini client error on %s: %s", model_name, e)
                raise 
            
    raise RuntimeError("All Gemini model fallbacks exhausted")


def load_back_to_postgres(weather_description: WeatherDescription):
    """Inserts structured LLM summaries back into target PostgreSQL table."""
    # One timestamp per run, in UTC without a timezone label, matching how
    # all_city_weather_data stores its timestamps.
    generated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with psycopg2.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS gemini_prompt(
                        city        VARCHAR(100),
                        summary     TEXT,
                        generated_at TIMESTAMP,
                        PRIMARY KEY (city, generated_at)        
                    )
                """)
                for city in weather_description.cities:
                    cursor.execute("""
                        INSERT INTO gemini_prompt (city, summary, generated_at)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (city, generated_at) DO NOTHING
                    """, (city.city, city.summary, generated_at))
            conn.commit()
        logger.info("Saved summaries to postgres")
    except psycopg2.Error as e:
        logger.error("Database loading error: %s", e)
        raise


def run_pipeline():
    logger.info("Starting Weather ETL Pipeline...")
    
    # 1. Extract
    raw_metrics = extract_from_postgres()
    if not raw_metrics:
        logger.warning("No metrics found to process.")
        return
        
    # 2. Transform
    structured_json = transform_weather_with_gemini(raw_metrics)
    
    # 3. Load
    load_back_to_postgres(structured_json)
    logger.info("Pipeline completed successfully!")


if __name__ == "__main__":
    run_pipeline()