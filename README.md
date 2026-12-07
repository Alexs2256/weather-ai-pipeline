# 🌤️ Weather AI Pipeline

[![Live Demo](https://img.shields.io/badge/Streamlit-Live%20Demo-red?style=for-the-badge&logo=streamlit)](https://weather-ai-pipeline-qhr9ghvc5zcefnmgqyuz7p.streamlit.app/)
[![Tableau Dashboard](https://img.shields.io/badge/Tableau-Analysis%20Dashboard-blue?style=for-the-badge&logo=tableau)](https://public.tableau.com/app/profile/alexander.stavrou/viz/WeatherPipelineDashboard/Dashboard1)

An automated weather data pipeline that fetches live weather data for global cities, generates AI-powered summaries using Google Gemini, detects severe weather alerts, and exposes the data through a REST API and interactive dashboard, orchestrated with Apache Airflow and deployed on AWS EC2 with Docker Compose. A BigQuery + dbt layer turns the stored readings into a tested, analysis-ready dataset.

> **Status:** The pipeline ran in production on AWS EC2 from Oct 13 to Nov 18, 2026 (36 consecutive days, 433 scheduled runs, no gap longer than 3 hours, verified with a SQL `LAG()` analysis). The server was paused on Nov 18, so the live demo shows data through that date. See [Data Analysis](#-data-analysis) for what the collected data showed and [Data Warehouse](#-data-warehouse-bigquery--dbt) for the BigQuery + dbt layer.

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

---

## ✨ Features

- **ETL Pipeline & AI Summaries:** Gathers live data from OpenWeatherMap for major cities and produces translated, Pydantic-validated reports using Google Gemini.
- **Alert & Storm Detection:** Multi-signal evaluation for extreme heat, frost, blizzards, fire weather, high winds, humidity, and pressure-drop storm tracking.
- **APIs & Dashboards:** Built-in FastAPI REST endpoints, a Streamlit live dashboard with alert banners, and browser-based multilingual Text-to-Speech (TTS).
- **Tested warehouse layer:** BigQuery + dbt staging model with data tests and a unit test on the wind-speed conversion.

---

## 📊 Data Analysis

After the pipeline stopped collecting, I analyzed the stored readings (4 cities: Berlin, London, New York, Tokyo) with SQL and Python and published the results as a [Tableau Public dashboard](https://public.tableau.com/app/profile/alexander.stavrou/viz/WeatherPipelineDashboard/Dashboard1). Production data covers 433 runs and 1,732 readings.

| Finding | Result |
|---|---|
| **Storm alerts predict rain** | Rain fell within the next 6 hours after **84%** of storm alerts (≥3 hPa pressure drop), compared with **15%** of readings with no alert. |
| **Humidity alert is noisy** | The high-humidity alert (>80%) fired on **46%** of readings (794 of 1,732), so it carries little information on its own. |
| **Wind alert never fired** | OpenWeatherMap returns wind speed in m/s (metric units), but the alert threshold assumes mph, so the wind alert could not trigger. The dbt staging layer converts to mph for analysis; the alert code in the pipeline itself is a known issue with a planned fix (convert m/s to mph before applying thresholds). |
| **Daily temperature pattern** | All four cities peak in mid-afternoon local time; New York has the largest daily swing. |
| **Pipeline reliability** | 433 consecutive runs with no gap longer than 3 hours. |

**Caveats:** There were only 32 storm alerts, so the 84% figure comes from a small sample, and it is an observed association, not a statistical test or a causal claim. Because the pipeline runs every 2 hours, the "3-hour" pressure comparison usually spans about 2 hours. Timestamps are stored in UTC and converted to each city's local time for the daily-pattern analysis.

---

## 🏢 Data Warehouse (BigQuery + dbt)

<img width="3200" height="1520" alt="image" src="https://github.com/user-attachments/assets/402c8d2e-61d2-426a-a600-bd6731aaf117" />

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

Core repository layout includes `dags/weather_etl_dag.py`, modular extraction/transformation plugins, the BigQuery export script (`plugins/weather_pipeline/export_bq.py`), the dbt project (`dbt/`), FastAPI (`api.py`), and the Streamlit interface (`dashboard.py`).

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
*   **Alert Rules:** Triggers automated warnings for Heat (>35°C), Extreme Heat (>35°C + >80% humidity), Fire Weather, Blizzards, Frost, High Winds (>40mph), High Humidity, and Storms (≥3 hPa pressure drop, compared against the reading from the 3-hour lookback).
*   **Known issue:** wind speed from OpenWeatherMap is in m/s, while the High Winds threshold is written in mph (see [Data Analysis](#-data-analysis)).

---

## 📸 Demo

| Airflow DAG | 🔴 Heat Warning Example |
|---|---|
| [![Airflow DAG Demo](https://img.youtube.com/vi/k_4H9EL21I4/maxresdefault.jpg)](https://www.youtube.com/watch?v=k_4H9EL21I4) | [![Heat Warning Example](https://img.youtube.com/vi/kU50Ca5e394/0.jpg)](https://www.youtube.com/watch?v=kU50Ca5e394) |
