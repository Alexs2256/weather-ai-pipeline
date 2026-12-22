# 🌤️ Weather AI Pipeline

[![CI](https://github.com/Alexs2256/weather-ai-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Alexs2256/weather-ai-pipeline/actions/workflows/ci.yml)

[![Live Demo](https://img.shields.io/badge/Streamlit-Live%20Demo-red?style=for-the-badge&logo=streamlit)](https://weather-ai-pipeline-qhr9ghvc5zcefnmgqyuz7p.streamlit.app/)

An automated weather data pipeline that fetches live weather data for global cities, generates AI-powered summaries using Google Gemini, detects severe weather alerts, and exposes the data through a REST API and interactive dashboard. Orchestrated with Apache Airflow and deployed with Docker Compose (first on AWS EC2, now on an Oracle Cloud Always Free server). Production data is modeled and tested with dbt in BigQuery, analyzed in Tableau (including a 7-day forecast accuracy study), and the code is checked by GitHub Actions CI.

> **Status:** the pipeline ran in production on AWS EC2 from Oct 13 to Nov 18, 2026 (433 scheduled runs), then paused. It was restarted on 22 Dec 2026 on an Oracle Cloud Always Free server, now covering seven cities and extra weather fields. The dbt models and forecast accuracy study below use the original four cities and the Oct 13 to Nov 18 window.

---

## 🏗️ Architecture

```
OpenWeatherMap API
       │
       ▼
  [Extract] ──► Raw weather data (temp, feels-like, min/max, humidity, pressure, wind,
                 conditions, cloud cover, visibility, description)
       │
       ▼
  [Transform] ──► Clean & structure data, detect weather conditions
       │
       ▼
  [Load] ──► PostgreSQL (all_city_weather_data)
       │
       ▼
  [Gemini LLM] ──► AI-generated summaries ──► PostgreSQL (gemini_prompt)
       │
       ├──► FastAPI  ──► REST endpoints (/weather, /weather/{city}, /weather/{city}/summary)
       │
       └──► Streamlit Dashboard ──► Live weather cards, alerts, text-to-speech
```

Orchestrated end-to-end by **Apache Airflow**, scheduled every 2 hours.

### Deployment architecture

```
AWS EC2 (Linux, Docker Compose)
  ├── Apache Airflow (scheduler + webserver) ──► runs the weather_etl DAG every 2 hours
  ├── FastAPI service
  └── Streamlit service
          │
          ▼
  Managed PostgreSQL (Neon)  ◄── also used by the Streamlit Cloud live demo
```

### Analytics layer

```
Neon PostgreSQL ──► export_bq.py ──► BigQuery (weather_raw.readings)
                                          │
                                          ▼
                              dbt: stg_weather_readings
                              (date window, dedup, units)
                              + data tests + 1 unit test
                                          │
                                          ▼
                                   Tableau dashboard

GFS 1–7 day forecasts ──► BigQuery ──► joined to production readings
                                       (UTC target time, same city)
                                          │
                                          ▼
                          Tableau forecast accuracy dashboard
```

---

## ✨ Features

- **ETL Pipeline** — Extracts live weather data from OpenWeatherMap for London, New York, Tokyo, Berlin, Athens, Cairo, and Nuuk
- **AI Summaries** — Google Gemini generates English weather reports with clothing and activity tips, using structured output validation (Pydantic), retries, and automatic model fallback
- **Weather Alert System** — Warnings for heat, frost, blizzard, fire weather, high winds, and storms, plus everyday advisories for rain, snow, thunderstorms, low visibility, wind, cold, and warm weather
- **Storm Detection** — Pressure drop analysis against a reading 3–4 hours earlier to detect incoming storms
- **FastAPI REST API** — Three endpoints to query current weather and AI summaries programmatically
- **Streamlit Dashboard** — Live weather cards with country flags, condition icons, feels-like, min/max temperature, cloud cover, visibility, and alert banners, plus a city selector
- **Text-to-Speech** — Browser-based text-to-speech reads each city's summary aloud
- **Cloud deployment** — Airflow, FastAPI, and Streamlit ran on an AWS EC2 Linux server using Docker Compose. Airflow now runs on an Oracle Cloud Always Free Arm server, and the dashboard on Streamlit Cloud
- **Docker** — PostgreSQL runs in a Docker container for easy local setup
- **Data Warehouse & Testing** — Production readings exported to BigQuery and modeled with dbt, with 53 data tests and a unit test across the project
- **Analysis** — Tableau Public dashboards measuring how well the storm alerts predicted rain, and how accurate 1–7 day temperature forecasts were against the pipeline's own readings
- **CI** — GitHub Actions runs linting, a DAG integrity test, and `dbt parse` on every push and pull request

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Orchestration | Apache Airflow |
| Data Source | OpenWeatherMap API |
| Database | PostgreSQL (Docker locally, Neon managed in the cloud) |
| LLM | Google Gemini 2.5 Flash |
| Validation | Pydantic |
| API | FastAPI + Uvicorn |
| Dashboard | Streamlit |
| Cloud / Deployment | Docker Compose on AWS EC2 (Oct to Nov 2026), Oracle Cloud Always Free (current) |
| Data Warehouse | Google BigQuery |
| Transformation & Testing | dbt (staging model, data tests, unit test) |
| Analysis | Tableau Public |
| CI | GitHub Actions (ruff, pytest, dbt parse) |
| Language | Python 3.10 |
| Packaging | pyproject.toml |

---

## 📁 Project Structure

```
weather-ai-pipeline/
├── dags/
│   └── weather_etl_dag.py       # Airflow DAG definition
├── plugins/
│   └── weather_pipeline/
│       ├── extract.py           # Fetches data from OpenWeatherMap
│       ├── transform.py         # Cleans and structures data
│       ├── load.py              # Loads data into PostgreSQL
│       ├── weather_prediction.py # Gemini LLM summaries + alert logic
│       ├── export_bq.py         # Exports readings and forecasts to BigQuery
│       ├── extract_forecast.py  # Downloads archived forecasts from Open-Meteo
│       └── settings.py          # Environment variable config
├── dbt/                         # BigQuery staging, intermediate and mart models, with tests
├── tests/                       # Airflow DAG integrity test
├── .github/workflows/ci.yml     # GitHub Actions CI
├── api.py                       # FastAPI REST API
├── dashboard.py                 # Streamlit dashboard
├── pyproject.toml
├── requirements.txt
└── .env.example
```

---

## ⚙️ Local Setup

### Prerequisites
- Python 3.10+
- Docker
- Apache Airflow
- OpenWeatherMap API key (free at [openweathermap.org](https://openweathermap.org))
- Google Gemini API key (free at [aistudio.google.com](https://aistudio.google.com))

### 1. Clone the repo
```bash
git clone https://github.com/Alexs2256/weather-ai-pipeline.git
cd weather-ai-pipeline
```

### 2. Create and activate a virtual environment
```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
pip install -e .
```

### 4. Set up environment variables
```bash
cp .env.example .env
```
Fill in your `.env`:
```
API_KEY=your_openweathermap_api_key
GEMINI_KEY=your_gemini_api_key
DB_HOST=localhost
DB_NAME=weather_db
DB_USER=postgres
DB_PASSWORD=your_password
DB_PORT=5432
```

### 5. Start PostgreSQL with Docker
```bash
docker run --name postgres-weather \
  -e POSTGRES_PASSWORD=your_password \
  -e POSTGRES_DB=weather_db \
  -p 5432:5432 \
  -d postgres
```

### 6. Set up Airflow
```bash
export AIRFLOW_HOME=$(pwd)
airflow db init
airflow users create \
  --username admin --password admin \
  --firstname Admin --lastname User \
  --role Admin --email admin@example.com
airflow scheduler &
airflow webserver &
```
> The `admin/admin` credentials are for local development only. Use a strong password on any server you deploy.

### 7. Run the pipeline
Trigger the `weather_etl` DAG from the Airflow UI at `http://localhost:8080`

### 8. Start the API
```bash
uvicorn api:app --reload
```

### 9. Start the dashboard
```bash
streamlit run dashboard.py
```

---

## ☁️ Deployment

### Current: Oracle Cloud Always Free

Since 22 Dec 2026, Airflow runs in Docker Compose on an Oracle Cloud Always Free Arm instance (Ubuntu). The dashboard stays on Streamlit Cloud and reads from the same Neon database.

```bash
git clone https://github.com/Alexs2256/weather-ai-pipeline.git
cd weather-ai-pipeline
# create .env from .env.example
sudo chown -R 50000:0 data     # lets the Airflow container write here
sudo docker compose up -d --build airflow
```

The Airflow UI is bound to localhost on the server, so it is opened through an SSH tunnel (`ssh -L 8080:localhost:8080 ...`). Code updates are a `git pull` on the server.

### Earlier: AWS EC2

The pipeline ran on a Linux AWS EC2 instance, with Airflow, the FastAPI service, and the Streamlit dashboard managed together through Docker Compose.

**Overview**
1. Launch an EC2 instance (Linux) and install Docker and Docker Compose.
2. Clone the repo and create a `.env` file with your API keys and database settings (point `DB_HOST` at your managed PostgreSQL instance, e.g. Neon, or a Postgres container).
3. Start the services:
   ```bash
   docker compose up -d
   ```
4. Open the Airflow UI and enable the `weather_etl` DAG. It then runs automatically every 2 hours.
5. Configure the instance's **security group** so only the ports you need are reachable, and restrict the Airflow UI to your own IP rather than the open internet.

**Operations**
- DAG failures are diagnosed through the task logs in the Airflow UI.
- Check service status and logs with `docker compose ps` and `docker compose logs <service>`.

**Security notes**
- Never commit `.env` or API keys. Use `.env.example` as the template.
- Do not expose the Airflow UI publicly without authentication and an IP restriction.

---

## 🔌 API Endpoints

Base URL (local): `http://127.0.0.1:8000`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/weather` | Current weather for all cities |
| GET | `/weather/{city}` | Current weather for a specific city |
| GET | `/weather/{city}/summary` | Gemini AI summary for a specific city |

Interactive docs available at: `http://127.0.0.1:8000/docs`

### Example Response — `/weather/London`
```json
{
  "city": "London",
  "temperature": 18.5,
  "humidity": 72,
  "pressure": 1015,
  "wind_speed": 4.47,
  "timestamp": "2026-06-24 20:00:07"
}
```

---

## 🚨 Weather Alert System

Alerts are generated automatically based on metric thresholds:

| Alert | Condition |
|---|---|
| 🟠 Heat Warning | Temp > 35°C |
| 🔴 Fire Weather Warning | Temp > 35°C + Wind ≥ 20mph + Humidity ≤ 25% |
| 🔵 Heat Advisory | Temp > 32°C, up to 35°C |
| 🟠 Extreme Heat Warning | Humidity > 80% + Temp ≥ 33°C |
| 🟠 Frost Warning | Temp < 0°C |
| 🔴 Blizzard Warning | Temp < 0°C + Wind ≥ 35mph |
| 🔵 High Wind Alert | Wind ≥ 40mph |
| 🔴 Storm Alert | Pressure falling by an average of ≥ 3hPa per 3 hours (measured over 3–4 hours) |
| 🔵 Rain / Snow / Thunderstorm Advisory | Current condition is rain or drizzle, snow, or thunderstorm |
| 🔵 Low Visibility Advisory | Visibility < 1,000 m |
| 🔵 Windy Advisory | Wind from 20mph up to 40mph |
| 🔵 Cold Advisory | Feels-like temp ≤ 0°C |
| 🔵 Warm Weather Advisory | Feels-like temp ≥ 28°C while the actual temp is 32°C or below |

The colors are how the dashboard shows each alert. Red marks storm, blizzard, and fire alerts, orange marks anything else called a warning, and blue marks the rest. The advisories that use feels-like, conditions, and visibility only apply to readings that have those values.

Wind arrives from OpenWeatherMap in m/s and is converted to mph before the wind thresholds are checked.

---

## 🧪 Data Warehouse & Data Quality (dbt + BigQuery)

After 36 days in production (433 scheduled runs), the readings were exported to BigQuery and modeled with dbt.

**Staging model:** `dbt/models/staging/stg_weather_readings.sql`
- Keeps only the production window (2026-10-13 through 2026-11-18 UTC), excluding test rows
- Removes duplicate loads (one row per city and timestamp, using `QUALIFY ROW_NUMBER()`)
- Renames columns with their units and converts wind speed from m/s to mph

**Tests:** `dbt/models/staging/_staging.yml`
- 16 data tests: not-null, unique keys, accepted city values, and valid ranges using a custom generic test (`dbt/tests/generic/in_range.sql`)
- 1 unit test confirming the m/s → mph conversion

The forecast models (`stg_weather_forecasts`, `int_forecast_vs_actual`, `fct_forecast_accuracy`) have their own tests, for 53 data tests in the whole project.

**Result:** 56 rows excluded; the model reconciles to the 1,732 production readings.

```bash
cd dbt
dbt build   # runs the model and all tests (needs BigQuery credentials)
```

---

## 📊 Analysis Findings (Tableau)

- Rain followed **84%** of pressure-drop storm alerts, vs. **15%** of readings with no alert
- Found and fixed a **units mismatch**: wind was stored in m/s but compared directly to mph thresholds, so the High Wind alert could never fire

[View the Tableau dashboard](https://public.tableau.com/app/profile/alexander.stavrou/viz/WeatherPipelineDashboard/Dashboard1)

---

## 🎯 Forecast Accuracy Analysis (BigQuery + Tableau)

**Question:** how accurate are 1–7 day temperature forecasts, and does that differ by city?

**Data:** 12,124 forecast-vs-actual pairs: 4 cities × 7 lead days × 433 readings, Oct–Nov 2026. Each forecast is matched to the pipeline's own reading for the same city and target time. Forecasts were requested in UTC and readings are stored in UTC, so the join compares UTC to UTC.

**Metrics**
- **Absolute error** = |forecast − actual|: how far off the forecast was
- **Bias** = forecast − actual: whether forecasts run warm (above 0) or cold (below 0)

### Debugging the data before trusting it

The first version of the analysis showed two results that didn't make sense:
- **New York's 1-day forecast was worse than its 7-day forecast** (avg error ≈ 2.55 °C, with bias ≈ −2.5 °C, so almost every 1-day forecast was too cold)
- **Tokyo's error stayed flat (≈ 1.8 °C) from day 1 to day 6**, instead of improving at shorter lead times

Steps taken:
1. **Ruled out a time-zone misalignment.** Shifted the forecasts by −10 to +10 hours and found the best-fitting shift for every city, before and after the late-October clock changes. All 8 results were 0 hours.
2. **Found the real cause.** The forecast API's default chose different weather models depending on city and lead day (for example, HRRR for New York day 1 and GFS for days 2–3), so the lead days were not comparable.
3. **Fixed it** by requesting the GFS global model for every city and lead day.

| | Before | After |
|---|---|---|
| New York, day-1 avg error | ≈ 2.55 °C | 0.94 °C |
| Tokyo, day-1 avg error | ≈ 1.8 °C | 1.17 °C |

After the fix, error rises with every added lead day in all four cities.

### Findings

| City | Avg error, day 1 | Avg error, day 7 | Bias (forecast − actual) |
|---|---|---|---|
| Berlin | ≈ 1.3 °C | ≈ 2.3 °C | ≈ +1.0 to +1.4 °C (warm) |
| London | ≈ 1.05 °C | ≈ 2.2 °C | ≈ +0.7 to +1.3 °C (warm) |
| New York | 0.94 °C | ≈ 2.45 °C | ≈ −0.2 to −0.85 °C (cold, growing with lead time) |
| Tokyo | 1.17 °C | ≈ 1.9 °C | ≈ +0.3 to +0.6 °C (slightly warm) |

Values marked ≈ are read from the dashboard.

- **Error roughly doubles over a week:** about 1 °C for next-day forecasts and about 2–2.4 °C at 7 days.
- **The ranking flips:** New York has the most accurate next-day forecast and the least accurate 7-day forecast; Tokyo holds up best at 7 days.
- **The largest misses (10 °C or more) are almost all at lead days 5–7**, during sudden warm spells and cold snaps.
- **GFS runs warm in Berlin.** After switching to GFS, Berlin's day-1 average forecast rose 0.57 °C and its bias rose 0.58 °C, so the change came from the model, not the matching.

**Remaining bias is reported, not corrected.** A model grid point and a city reading can genuinely differ, so the data was not adjusted or filtered to shrink the bias.

**Limits:** one model (GFS), four cities, about five weeks in autumn, measured against OpenWeatherMap readings rather than official weather stations. The biases may differ in other seasons or against station data.

[View the forecast accuracy dashboard](https://public.tableau.com/app/profile/alexander.stavrou/viz/Book1_17974840059440/Dashboard1)

Forecast data: [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0), GFS global model.

---

## ✅ CI

Every push and pull request runs `.github/workflows/ci.yml`:
- **ruff**: lints the Python code
- **pytest**: checks that the Airflow DAG loads with no import errors and has 4 tasks
- **dbt parse**: checks the dbt project compiles, using a dummy profile (no warehouse credentials needed)

---

## 📸 Demo

### Airflow DAG
[![Airflow DAG Demo](https://img.youtube.com/vi/k_4H9EL21I4/maxresdefault.jpg)](https://www.youtube.com/watch?v=k_4H9EL21I4)

### 🔴 Heat Warning Example
[![Heat Warning Example](https://img.youtube.com/vi/kU50Ca5e394/0.jpg)](https://www.youtube.com/watch?v=kU50Ca5e394)
