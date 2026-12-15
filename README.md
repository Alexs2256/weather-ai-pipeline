# 🌤️ Weather AI Pipeline

[![CI](https://github.com/Alexs2256/weather-ai-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Alexs2256/weather-ai-pipeline/actions/workflows/ci.yml)

[![Live Demo](https://img.shields.io/badge/Streamlit-Live%20Demo-red?style=for-the-badge&logo=streamlit)](https://weather-ai-pipeline-qhr9ghvc5zcefnmgqyuz7p.streamlit.app/)
[![Tableau Dashboard](https://img.shields.io/badge/Tableau-Analysis%20Dashboard-blue?style=for-the-badge&logo=tableau)](https://public.tableau.com/app/profile/alexander.stavrou/viz/WeatherPipelineDashboard/Dashboard1)

<<<<<<< HEAD
An automated weather data pipeline that fetches live weather data for global cities, generates AI-powered summaries using Google Gemini, detects severe weather alerts, and exposes the data through a REST API and interactive dashboard. Orchestrated with Apache Airflow and deployed on AWS EC2 with Docker Compose. Production data is modeled and tested with dbt in BigQuery, analyzed in Tableau, and the code is checked by GitHub Actions CI.
=======
An automated weather data pipeline that fetches live weather data for global cities, generates AI-powered summaries using Google Gemini, detects severe weather alerts, and exposes the data through a REST API and interactive dashboard, orchestrated with Apache Airflow and deployed on AWS EC2 with Docker Compose. A BigQuery + dbt layer turns the stored readings into a tested, analysis-ready dataset.

> **Status:** The pipeline ran in production on AWS EC2 from Oct 13 to Nov 18, 2026 (36 consecutive days, 433 scheduled runs, no gap longer than 3 hours, verified with a SQL `LAG()` analysis). The server was paused on Nov 18, so the live demo shows data through that date. See [Data Analysis](#-data-analysis) for what the collected data showed and [Data Warehouse](#-data-warehouse-bigquery--dbt) for the BigQuery + dbt layer.
>>>>>>> 6e304bf (Restore README sections, fix .gitignore, 404 message, and summary timestamps)

---

## 🏗️ Architecture

<img width="1408" height="768" alt="Weather AI Data Pipeline Architecture" src="https://github.com/user-attachments/assets/443444ef-ac10-4c13-af74-d59dd629ccd0" />

<img width="1408" height="768" alt="image" src="https://github.com/user-attachments/assets/9a018cb3-8621-4cb7-8648-3ce69f2c60cd" />

Orchestrated end-to-end by **Apache Airflow** and scheduled every 2 hours via a containerized AWS EC2 Linux setup connecting to a managed PostgreSQL database (Neon).

**Warehouse layer (added after the production run):**

```
Neon PostgreSQL ──(read-only login)──▶ export_bq.py ──▶ BigQuery weather_raw.readings
                                                              │
                                                              ▼
                                         dbt staging view: stg_weather_readings
                                                              │
                                                              ▼
                                          dbt tests (16 data tests + 1 unit test)
```

### Analytics layer

```
Neon PostgreSQL ──► export_bq.py ──► BigQuery (weather_raw.readings)
                                          │
                                          ▼
                              dbt: stg_weather_readings
                              (date window, dedup, units)
                              + 16 data tests + 1 unit test
                                          │
                                          ▼
                                   Tableau dashboard
```

---

## ✨ Features

<<<<<<< HEAD
- **ETL Pipeline** — Extracts live weather data from OpenWeatherMap for London, New York, Tokyo, and Berlin
- **AI Summaries** — Google Gemini generates natural language weather reports, written in the local language first then translated to English, with structured output validation (Pydantic) and automatic model fallback
- **Weather Alert System** — Multi-signal detection for heat, frost, blizzard, fire weather, high winds, humidity, and storm conditions
- **Storm Detection** — Pressure drop analysis against a reading 3–4 hours earlier to detect incoming storms
- **FastAPI REST API** — Three endpoints to query current weather and AI summaries programmatically
- **Streamlit Dashboard** — Live weather cards with country flags, condition icons, and alert banners
- **Multilingual TTS** — Browser-based text-to-speech reads summaries in Japanese (Tokyo), German (Berlin), British English (London), and American English (New York)
- **Cloud deployment** — Airflow, FastAPI, and Streamlit run on an AWS EC2 Linux server using Docker Compose
- **Docker** — PostgreSQL runs in a Docker container for easy local setup
- **Data Warehouse & Testing** — Production readings exported to BigQuery and modeled with dbt, with 16 data tests and a unit test
- **Analysis** — Tableau Public dashboard measuring how well the storm alerts predicted rain
- **CI** — GitHub Actions runs linting, a DAG integrity test, and `dbt parse` on every push and pull request
=======
- **ETL Pipeline & AI Summaries:** Gathers live data from OpenWeatherMap for major cities and produces translated, Pydantic-validated reports using Google Gemini.
- **Alert & Storm Detection:** Multi-signal evaluation for extreme heat, frost, blizzards, fire weather, high winds, humidity, and pressure-drop storm tracking.
- **APIs & Dashboards:** Built-in FastAPI REST endpoints, a Streamlit live dashboard with alert banners, and browser-based multilingual Text-to-Speech (TTS).
- **Tested warehouse layer:** BigQuery + dbt staging model with data tests and a unit test on the wind-speed conversion.
- **CI:** GitHub Actions runs ruff linting, a pytest check that the Airflow DAG loads with its 4 tasks, and `dbt deps` + `dbt parse` on every push and pull request.
>>>>>>> 6e304bf (Restore README sections, fix .gitignore, 404 message, and summary timestamps)

---

## 📊 Data Analysis

After the pipeline stopped collecting, I analyzed the stored readings (4 cities: Berlin, London, New York, Tokyo) with SQL and Python and published the results as a [Tableau Public dashboard](https://public.tableau.com/app/profile/alexander.stavrou/viz/WeatherPipelineDashboard/Dashboard1). Production data covers 433 runs and 1,732 readings.

| Finding | Result |
|---|---|
<<<<<<< HEAD
| Orchestration | Apache Airflow |
| Data Source | OpenWeatherMap API |
| Database | PostgreSQL (Docker locally, Neon managed in the cloud) |
| LLM | Google Gemini 2.5 Flash |
| Validation | Pydantic |
| API | FastAPI + Uvicorn |
| Dashboard | Streamlit |
| Cloud / Deployment | AWS EC2, Docker Compose |
| Data Warehouse | Google BigQuery |
| Transformation & Testing | dbt (staging model, data tests, unit test) |
| Analysis | Tableau Public |
| CI | GitHub Actions (ruff, pytest, dbt parse) |
| Language | Python 3.10 |
| Packaging | pyproject.toml |
=======
| **Storm alerts predict rain** | Rain fell within the next 6 hours after **84%** of storm alerts (≥3 hPa pressure drop), compared with **15%** of readings with no alert. |
| **Humidity alert is noisy** | The high-humidity alert (>80%) fired on **46%** of readings (794 of 1,732), so it carries little information on its own. |
| **Wind alert never fired** | OpenWeatherMap returns wind speed in m/s (metric units), but the alert threshold assumed mph, so the wind alert could not trigger during the production run. **Fixed since:** the pipeline now converts m/s to mph before applying thresholds, and the dbt staging layer does the same conversion for analysis. |
| **Daily temperature pattern** | All four cities peak in mid-afternoon local time; New York has the largest daily swing. |
| **Pipeline reliability** | 433 consecutive runs with no gap longer than 3 hours. |

**Caveats:** There were only 32 storm alerts, so the 84% figure comes from a small sample, and it is an observed association, not a statistical test or a causal claim. Because the pipeline runs every 2 hours, the "3-hour" pressure comparison usually spanned about 2 hours during the production run. **Fixed since:** the storm check now compares against the first reading at least 3 hours old (about 4 hours back) and scales the drop to a 3-hour rate. Timestamps are stored in UTC and converted to each city's local time for the daily-pattern analysis.
>>>>>>> 6e304bf (Restore README sections, fix .gitignore, 404 message, and summary timestamps)

---

## 🏢 Data Warehouse (BigQuery + dbt)

<<<<<<< HEAD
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
│       ├── export_bq.py         # Exports readings to BigQuery
│       └── settings.py          # Environment variable config
├── dbt/                         # BigQuery staging model and tests
├── tests/                       # Airflow DAG integrity test
├── .github/workflows/ci.yml     # GitHub Actions CI
├── api.py                       # FastAPI REST API
├── dashboard.py                 # Streamlit dashboard
├── pyproject.toml
├── requirements.txt
└── .env.example
```
=======
<img width="3200" height="1520" alt="image" src="https://github.com/user-attachments/assets/402c8d2e-61d2-426a-a600-bd6731aaf117" />
>>>>>>> 6e304bf (Restore README sections, fix .gitignore, 404 message, and summary timestamps)

After the production run, I loaded the stored readings into BigQuery and built a dbt project on top of them.

**What it does**

| Layer | Object | Purpose |
|---|---|---|
| Raw | `weather_raw.readings` | Untouched copy of the Neon table (1,788 rows). |
| Staging | `weather_analytics.stg_weather_readings` (view) | Filters to the production window (Oct 13 to Nov 18, 2026), deduplicates, renames columns, and adds `wind_speed_mph` (m/s × 2.23694). Returns 1,732 rows. |

The raw table includes 56 rows outside the production window (early test runs and one local test run on Dec 6); staging excludes them, so counts reconcile to the original analysis.

**Tests** (`dbt build`: 18 of 18 pass)
- `not_null` on every staging column and `unique` on `reading_id`
- `accepted_values` on the four cities
- Range checks on temperature, humidity, pressure, and wind speed (m/s and mph)
- A dbt unit test: 10 m/s converts to 22.37 mph. A range check alone cannot catch an m/s vs. mph mix-up, because the same number is plausible in both units.

**Next:** daily city summary and storm-alert outcome marts, then running dbt from the Airflow DAG.

**Run it**

```bash
# 1. Load Neon -> BigQuery (read-only Neon login; full backfill)
export NEON_RO_HOST=... NEON_RO_DB=... NEON_RO_USER=... NEON_RO_PASSWORD=...
export GCP_PROJECT_ID=... GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json
python plugins/weather_pipeline/export_bq.py --full

# 2. Build and test the dbt models
cd dbt
dbt debug --profiles-dir .
dbt build --profiles-dir .
```

Never commit the service-account key or `.env`. If your dbt version prompts you to log in to dbt State, it is optional and can be turned off with `DBT_ENGINE_MANAGE_STATE=0`.

---

## 🛠️ Tech Stack & Structure

*   **Orchestration & Backend:** Apache Airflow, Python 3.10, FastAPI, Uvicorn, Pydantic.
*   **Data & AI:** OpenWeatherMap API, Google Gemini 2.5 Flash, PostgreSQL (Docker/Neon).
*   **Warehouse & Transformation:** BigQuery, dbt (dbt-bigquery).
*   **Deployment:** AWS EC2, Docker Compose, Streamlit.
*   **Analysis:** SQL, Python (pandas), Tableau Public.

*   **Quality & CI:** GitHub Actions, ruff, pytest.

Core repository layout includes `dags/weather_etl_dag.py`, modular extraction/transformation plugins, the BigQuery export script (`plugins/weather_pipeline/export_bq.py`), the dbt project (`dbt/`), FastAPI (`api.py`), the Streamlit interface (`dashboard.py`), tests (`tests/`), and the CI workflow (`.github/workflows/ci.yml`).

---

## ⚙️ Local Setup & Deployment

1.  **Clone & Environment:** Clone the repository, create a Python virtual environment, and install dependencies via `requirements.txt` and `pip install -e .`.
2.  **Configuration:** Copy `.env.example` to `.env` and configure your OpenWeatherMap API key, Gemini API key, and PostgreSQL credentials. Do not run the pipeline against a database whose data you want to keep unchanged, since each run writes new readings.
3.  **Services & Execution:** Launch PostgreSQL via Docker, initialize Apache Airflow (`admin/admin` for local testing), start the Airflow scheduler/webserver, and trigger the `weather_etl` DAG at `http://localhost:8080`.
4.  **Run Interfaces:** Start the FastAPI server using `uvicorn api:app --reload` and launch the dashboard with `streamlit run dashboard.py`.
5.  **AWS EC2 Production:** For cloud deployments, provision a Linux EC2 instance, populate your environment variables pointing `DB_HOST` to a managed database like Neon, and spin up services using `docker compose up -d`. Ensure security groups restrict public exposure of the Airflow UI.
6.  **Warehouse (optional):** See [Data Warehouse](#-data-warehouse-bigquery--dbt) to load the data into BigQuery and run the dbt models.

---

## 🔌 API Endpoints & Alert Thresholds

*   **API Base URL (`http://127.0.0.1:8000`):** Access `/weather` (all cities), `/weather/{city}` (specific city), and `/weather/{city}/summary` (AI-generated reports), with interactive documentation available at `/docs`.
*   **Alert Rules:** Triggers automated warnings for Heat (>32°C), Heat Advisory (>35°C), Extreme Heat (>35°C + >80% humidity), Fire Weather (>35°C + wind ≥20mph + humidity ≤25%), Blizzards (<0°C + wind ≥35mph), Frost (<0°C), High Winds (≥40mph), High Humidity (>80%), and Storms (pressure falling ≥3 hPa per 3 hours, measured against the first reading at least 3 hours old).
*   **Units:** OpenWeatherMap returns wind speed in m/s; it is converted to mph before the wind thresholds are applied.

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

## ✅ CI

Every push and pull request runs `.github/workflows/ci.yml`:
- **ruff**: lints the Python code
- **pytest**: checks that the Airflow DAG loads with no import errors and has 4 tasks
- **dbt parse**: checks the dbt project compiles, using a dummy profile (no warehouse credentials needed)

---

## 📸 Demo

| Airflow DAG | 🔴 Heat Warning Example |
|---|---|
| [![Airflow DAG Demo](https://img.youtube.com/vi/k_4H9EL21I4/maxresdefault.jpg)](https://www.youtube.com/watch?v=k_4H9EL21I4) | [![Heat Warning Example](https://img.youtube.com/vi/kU50Ca5e394/0.jpg)](https://www.youtube.com/watch?v=kU50Ca5e394) |
