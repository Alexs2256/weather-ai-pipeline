import logging
import json
import pandas as pd
import psycopg2
import pytz
import streamlit as st
import streamlit.components.v1 as components
from google.oauth2 import service_account
from plugins.weather_pipeline import pipeline
from plugins.weather_pipeline.alerts import parse_alert_rule, read_forecasts_from_bigquery, interpret_forecast
from plugins.weather_pipeline.weather_prediction import get_weather_alert, add_city_timezones, MS_TO_MPH, CITY_TIMEZONES
from plugins.weather_pipeline.weather_prediction import run_pipeline
from plugins.weather_pipeline.extract import add_custom_city, get_cities, get_weather_data, API_KEY
# source ~/airflow_venv/bin/activate
# streamlit run projects/DataEngineerProj1/dashboard.py

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# Handle both local development and Streamlit Cloud secrets seamlessly
try:
    _use_st_secrets = "DB_HOST" in st.secrets
except Exception:
    _use_st_secrets = False

if _use_st_secrets:
    DB_CONFIG = {
        "host": st.secrets["DB_HOST"],
        "dbname": st.secrets["DB_NAME"],
        "user": st.secrets["DB_USER"],
        "password": st.secrets["DB_PASSWORD"],
        "port": st.secrets["DB_PORT"],
        "sslmode": "require",
    }

else:
    from plugins.weather_pipeline.settings import settings
    DB_CONFIG = {
        "host": settings.db_host,
        "dbname": settings.db_name,
        "user": settings.db_user,
        "password": settings.db_password,
        "port": settings.db_port,
        "sslmode": "require" if "neon" in settings.db_host else "prefer",
    }

LATEST_ALL_CITIES_SQL = """
    SELECT DISTINCT ON (city)
        city, temperature, humidity, pressure, wind_speed, description, timestamp,
        feels_like, temp_min, temp_max, main, clouds, visibility
    FROM all_city_weather_data
    ORDER BY city, timestamp DESC;
"""

LATEST_SUMMARIES_SQL = """
    SELECT DISTINCT ON (city)
        city, summary
    FROM gemini_prompt
    ORDER BY city, generated_at DESC;
"""

# Counts back from the city's newest reading, so a paused pipeline still shows a chart.
HISTORY_SQL = """
    SELECT timestamp, temperature, feels_like, wind_speed
    FROM all_city_weather_data
    WHERE city = %s
      AND timestamp >= (
          SELECT MAX(timestamp) FROM all_city_weather_data WHERE city = %s
      ) - INTERVAL '48 hours'
    ORDER BY timestamp;
"""

# Chart colors: blue, then orange.
CHART_BLUE = "#257de0"
CHART_ORANGE = "#f47230"

# The seven built-in cities plus 20 added by users.
MAX_CITIES = 27

@st.cache_data(ttl=600)
def fetch_latest_records() -> list[dict]:
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute(LATEST_ALL_CITIES_SQL)
            rows = cursor.fetchall()
    records = []
    for i in range(len(rows)):
        row = rows[i]
        record = {}
        record["city"] = row[0]
        record["temperature"] = row[1]
        record["humidity"] = row[2]
        record["pressure"] = row[3]
        record["wind_speed"] = row[4]
        record["description"] = row[5]
        record["timestamp"] = row[6]
        record["feels_like"] = row[7]
        record["temp_min"] = row[8]
        record["temp_max"] = row[9]
        record["main"] = row[10]
        record["clouds"] = row[11]
        record["visibility"] = row[12]
        records.append(record)
    return records

@st.cache_data(ttl=600)
def get_all_summaries() -> dict[str, str]:
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute(LATEST_SUMMARIES_SQL)
            rows = cursor.fetchall()
    return {row[0]: row[1] for row in rows}

def format_timestamp(ts, timezone_str):
    tz = pytz.timezone(timezone_str)
    if ts.tzinfo is None:
        ts = pytz.utc.localize(ts)
    return ts.astimezone(tz).strftime("%Y-%m-%d %I:%M %p %Z")

def format_temperature(celsius):
    if celsius is None:
        return "N/A"
    fahrenheit = round(celsius * 9/5 + 32, 2)
    return f"{celsius}°C / {fahrenheit}°F"

def speak_summary(text: str, city: str):
    """Renders a TTS button using the browser's built-in speechSynthesis API."""
    clean_text = text.replace("**", "").replace("`", "'")
    clean_js = json.dumps(clean_text)

    html = f"""
    <button id="speak-btn-{city}" style="background:#1f77b4; color:white; border:none; padding:8px 16px;
                border-radius:8px; cursor:pointer; font-size:14px; margin-right:8px;">
        🔊 Read {city} Summary
    </button>
    <button onclick="window.speechSynthesis.cancel();"
        style="background:#555; color:white; border:none; padding:8px 16px;
                border-radius:8px; cursor:pointer; font-size:14px;">
        ⏹ Stop
    </button>
    <script>
        document.getElementById('speak-btn-{city}').addEventListener('click', function() {{
            window.speechSynthesis.cancel();
            var uE = new SpeechSynthesisUtterance({clean_js});
            uE.lang = 'en-US';
            window.speechSynthesis.speak(uE);
        }});
    </script>
    """

    components.html(html, height=50)


@st.cache_data(ttl=600)
def fetch_history(city):
    """Returns the last 48 hours of readings for one city, in its local time."""
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute(HISTORY_SQL, (city, city))
            rows = cursor.fetchall()

    tz = pytz.timezone(CITY_TIMEZONES.get(city, "UTC"))
    times = []
    temperatures = []
    feels_likes = []
    wind_speeds = []

    for i in range(len(rows)):
        timestamp, temperature, feels_like, wind_speed = rows[i]
        # Drop the zone label after converting, so the chart shows the city's clock.
        local_time = pytz.utc.localize(timestamp).astimezone(tz).replace(tzinfo=None)
        times.append(local_time)
        temperatures.append(temperature)
        feels_likes.append(feels_like)
        wind_speeds.append(wind_speed * MS_TO_MPH)

    history = pd.DataFrame()
    history["Local time"] = times
    history["Temperature"] = temperatures
    history["Feels like"] = feels_likes
    history["Wind (mph)"] = wind_speeds
    return history

def render_charts(city):
    history = fetch_history(city)
    if len(history) < 2:
        st.caption("Not enough readings yet to draw charts.")
        return

    st.subheader("Temperature, last 48 hours (°C)")
    st.line_chart(
        history,
        x="Local time",
        y=["Temperature", "Feels like"],
        color=[CHART_BLUE, CHART_ORANGE],
    )

    st.subheader("Wind speed, last 48 hours (mph)")
    st.line_chart(history, x="Local time", y="Wind (mph)", color=CHART_BLUE)

    with st.expander("Show chart data"):
        st.dataframe(history, hide_index=True)

def get_bigquery_credentials():
    """Returns the service account from Streamlit secrets, or None to use the local .env setup."""
    try:
        if "gcp_service_account" not in st.secrets:
            return None
    except Exception:
        return None
    return service_account.Credentials.from_service_account_info(dict(st.secrets["gcp_service_account"]))

def add_city():
    """Lets the user add a city for the pipeline to track."""
    st.subheader("Add your city")
    with st.form("add_city"):
        city = st.text_input("City name", placeholder="Leeds", max_chars=100)
        time_zone = st.selectbox(
            "Time zone",
            pytz.common_timezones,
            index=None,
            placeholder="Type to search, e.g. Europe/London",
        )
        asked = st.form_submit_button("Add city")

    if not asked:
        return
    if not city.strip() or time_zone is None:
        st.warning("Enter a city and pick a time zone.")
        return

    try:
        # get_cities also creates the table if it does not exist yet.
        if len(get_cities()) >= MAX_CITIES:
            st.warning("The city list is full.")
            return

        data = get_weather_data(city.strip(), API_KEY)
        if data is None:
            st.error("That city could not be found.")
            return

        # Use the service's spelling, so "leeds" and "Leeds" are not saved twice.
        add_custom_city(data["name"], time_zone)
        st.success(data["name"] + " added. Its weather will appear within 2 hours.")
    except Exception:
        logger.exception("Adding a city failed")
        st.error("The city could not be added. Please try again later.")


def render_forecast_question():
    """A question box for forecasts. It never saves alerts or sends messages."""
    st.subheader("Ask about the forecast")
    with st.form("forecast_question"):
        question = st.text_input(
            "Your question",
            placeholder="What will London be like tomorrow morning?",
            max_chars=200,
        )
        asked = st.form_submit_button("Ask")

    if not asked or not question.strip():
        return

    try:
        with st.spinner("Checking the forecast..."):
            rule = parse_alert_rule(question)
            if not rule.supported:
                st.warning(rule.reason)
                return
            if not rule.is_forecast:
                st.info("This box answers forecast questions only, such as 'Tokyo in 3 hours'.")
                return
            forecasts = read_forecasts_from_bigquery(rule, get_bigquery_credentials())
            if len(forecasts) == 0:
                st.info("No forecast is available for that time.")
                return
            st.success(interpret_forecast(forecasts, question))
    except Exception:
        logger.exception("The forecast question failed")
        st.error("The forecast could not be loaded. Please try again later.")

def render_city_card(record: dict, summaries: dict[str, str], cursor):
    city = record["city"]

    flags = {
        "London":   "https://flagcdn.com/w40/gb.png",
        "New York": "https://flagcdn.com/w40/us.png",
        "Tokyo":    "https://flagcdn.com/w40/jp.png",
        "Berlin":   "https://flagcdn.com/w40/de.png",
        "Athens":   "https://flagcdn.com/w40/gr.png",
        "Cairo":    "https://flagcdn.com/w40/eg.png",
        "Nuuk":     "https://flagcdn.com/w40/gl.png",
    }

    flag_url = flags.get(city, "")

    st.markdown(
        f"""
        <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">
            <img src="{flag_url}" style="height: 28px; border-radius: 3px;">
            <h2 style="margin: 0; color: white; font-family: Arial, sans-serif;">{city}</h2>
        </div>
        """,
        unsafe_allow_html=True
    )

    col1, col2, col3, col4 = st.columns(4)
    fahrenheit = round(record['temperature'] * 9/5 + 32, 2)
    col1.metric("🌡️ Temperature", f"{record['temperature']}°C / {fahrenheit}°F")
    col2.metric("💧 Humidity",    f"{record['humidity']}%")
    col3.metric("🔵 Pressure",    f"{record['pressure']} hPa")
    col4.metric("💨 Wind Speed",  f"{record['wind_speed'] * MS_TO_MPH:.1f} mph")

    feels_col, min_col, max_col, _ = st.columns(4)
    feels_col.metric("🤔 Feels Like", format_temperature(record["feels_like"]))
    min_col.metric("🔽 Min Right Now", format_temperature(record["temp_min"]))
    max_col.metric("🔼 Max Right Now", format_temperature(record["temp_max"]))

    conditions_text = "N/A"
    if record["main"] is not None:
        conditions_text = record["main"]

    clouds_text = "N/A"
    if record["clouds"] is not None:
        clouds_text = f"{record['clouds']}%"

    visibility_text = "N/A"
    if record["visibility"] is not None:
        visibility_text = f"{record['visibility'] / 1000:.1f} km"

    conditions_col, clouds_col, visibility_col, _ = st.columns(4)
    conditions_col.metric("🌍 Conditions", conditions_text)
    clouds_col.metric("☁️ Cloud Cover", clouds_text)
    visibility_col.metric("👁️ Visibility", visibility_text)

    rain_col, _ = st.columns([1, 3])
    
    weather_description = record["description"]

    if "thunderstorm" in weather_description.lower():
        rain_col.metric("⛈️ Thunderstorm", f"{record['description']}")
    elif "snow" in weather_description.lower() or "sleet" in weather_description.lower():
        rain_col.metric("🌨️ Snowfall", f"{record['description']}")
    elif "drizzle" in weather_description.lower():
        rain_col.metric("🌦️ Drizzle", f"{record['description']}")
    elif "rain" in weather_description.lower():
        rain_col.metric("🌧️ Rainfall", f"{record['description']}")
    elif "fog" in weather_description.lower() or "mist" in weather_description.lower():
        rain_col.metric("🌫️ Fog", f"{record['description']}")
    elif "cloud" in weather_description.lower():
        rain_col.metric("☁️ Cloudy", f"{record['description']}")
    elif weather_description == "clear sky":
        rain_col.metric("☀️ Clear Sky", f"{record['description']}")
    else:
        rain_col.metric("🌤️", f"{record['description']}")
    
    tz_str = CITY_TIMEZONES.get(city, "UTC")
    formatted_time = format_timestamp(record['timestamp'], tz_str)
    st.caption(f"Last updated: {formatted_time}")

    # --- Weather Alerts ---
    alerts = get_weather_alert([
        city,
        record["temperature"],
        record["humidity"],
        record["pressure"],
        record["wind_speed"],
        record["description"],
        record["timestamp"],
        record["feels_like"],
        record["main"],
        record["visibility"],
    ], cursor)

    if alerts:
        for alert in alerts:
            if any(k in alert for k in ("STORM", "BLIZZARD", "FIRE")):
                st.error(f"🔴 {alert}")
            elif "WARNING" in alert:
                st.warning(f"🟠 {alert}")
            else:
                st.info(f"🔵 {alert}")

    summary = summaries.get(city, "No summary available.")

    st.markdown(
        f"""
        <div style="
            background-color: #ffffff;
            border: 1px solid #e0e0e0;
            border-radius: 12px;
            padding: 20px 24px;
            margin-bottom: 16px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            color: #000000;
            font-size: 15px;
            font-family: Georgia, serif;
            line-height: 1.6;
        ">
            {summary}
        </div>
        """,
        unsafe_allow_html=True
    )

    speak_summary(summary, city)
    st.divider()

def main():
    st.set_page_config(page_title="Weather Dashboard", page_icon="🌤️", layout="wide")
    st.title("🌤️ Global Weather Dashboard")
    st.caption("Live conditions powered by OpenWeatherMap + Gemini")

    if st.button("🔄 Refresh Data"):
        st.cache_data.clear()
        try:
            with st.spinner("Executing weather pipeline..."):
                pipeline.run_pipeline()
                run_pipeline() #Runs the weather prediction
            st.success("Pipeline executed successfully!")
        except Exception as e:
            st.error(f"Pipeline execution failed: {e}")

    st.link_button("📣 Get weather alerts on Telegram", "https://t.me/alexs_weather_alerts")
    render_forecast_question()
    add_city()

    try:
        add_city_timezones()
        records = fetch_latest_records()
        summaries = get_all_summaries()
    except Exception as e:
        st.error(f"Failed to load weather data: {e}")
        return

    if not records:
        st.warning("No data found. Run the pipeline first.")
        return
    
    city_options = ["All cities"]
    for i in range(len(records)):
        city_options.append(records[i]["city"])
    selected_city = st.selectbox("Show city", city_options)

    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            for i in range(len(records)):
                if selected_city == "All cities" or selected_city == records[i]["city"]:
                    render_city_card(records[i], summaries, cursor)

    # Charts are only shown for a single city, to keep "All cities" uncluttered.
    if selected_city != "All cities":
        render_charts(selected_city)


if __name__ == "__main__":
    main()