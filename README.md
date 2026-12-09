# 🌤️ Weather AI Pipeline

[![CI](https://github.com/Alexs2256/weather-ai-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Alexs2256/weather-ai-pipeline/actions/workflows/ci.yml)

[![Live Demo](https://img.shields.io/badge/Streamlit-Live%20Demo-red?style=for-the-badge&logo=streamlit)](https://weather-ai-pipeline-qhr9ghvc5zcefnmgqyuz7p.streamlit.app/)

An automated weather data pipeline that fetches live weather data for global cities, generates AI-powered summaries using Google Gemini, detects severe weather alerts, and exposes the data through a REST API and interactive dashboard. Orchestrated with Apache Airflow and deployed on AWS EC2 with Docker Compose.

---

## 🏗️ Architecture

```
OpenWeatherMap API
       │
       ▼
  [Extract] ──► Raw weather data (temp, humidity, pressure, wind, description)
       │
       ▼
  [Transform] ──► Clean & structure data, detect weather conditions
       │
       ▼
  [Load] ──► PostgreSQL (all_city_weather_data)
       │
       ▼
  [Gemini LLM] ──► AI-generated multilingual summaries ──► PostgreSQL (gemini_prompt)
       │
       ├──► FastAPI  ──► REST endpoints (/weather, /weather/{city}, /weather/{city}/summary)
       │
       └──► Streamlit Dashboard ──► Live weather cards, alerts, multilingual TTS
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

---

## ✨ Features

- **ETL Pipeline** — Extracts live weather data from OpenWeatherMap for London, New York, Tokyo, and Berlin
- **AI Summaries** — Google Gemini generates natural language weather reports, written in the local language first then translated to English, with structured output validation (Pydantic) and automatic model fallback
- **Weather Alert System** — Multi-signal detection for heat, frost, blizzard, fire weather, high winds, humidity, and storm conditions
- **Storm Detection** — Pressure drop analysis against a reading 3–4 hours earlier to detect incoming storms
- **FastAPI REST API** — Three endpoints to query current weather and AI summaries programmatically
- **Streamlit Dashboard** — Live weather cards with country flags, condition icons, and alert banners
- **Multilingual TTS** — Browser-based text-to-speech reads summaries in Japanese (Tokyo), German (Berlin), British English (London), and American English (New York)
- **Cloud deployment** — Airflow, FastAPI, and Streamlit run on an AWS EC2 Linux server using Docker Compose
- **Docker** — PostgreSQL runs in a Docker container for easy local setup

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
| Cloud / Deployment | AWS EC2, Docker Compose |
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
│       └── settings.py          # Environment variable config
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

## ☁️ Deployment (AWS EC2)

The pipeline runs on a Linux AWS EC2 instance, with Airflow, the FastAPI service, and the Streamlit dashboard managed together through Docker Compose.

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
| 🔴 Heat Warning | Temp > 35°C |
| 🔴 Extreme Heat Warning | Temp > 35°C + Humidity > 80% |
| 🔴 Fire Weather Warning | Temp > 35°C + Wind > 20mph + Humidity < 25% |
| 🔴 Blizzard Warning | Temp < 0°C + Wind > 35mph |
| 🟠 Frost Warning | Temp < 0°C |
| 🟠 High Wind Warning | Wind > 40mph |
| 🔴 Storm Alert | Pressure falling by an average of ≥ 3hPa per 3 hours (measured over 3–4 hours) |
| 🔵 High Humidity Alert | Humidity > 80% |

---

## 📸 Demo

### Airflow DAG
[![Airflow DAG Demo](https://img.youtube.com/vi/k_4H9EL21I4/maxresdefault.jpg)](https://www.youtube.com/watch?v=k_4H9EL21I4)

### 🔴 Heat Warning Example
[![Heat Warning Example](https://img.youtube.com/vi/kU50Ca5e394/0.jpg)](https://www.youtube.com/watch?v=kU50Ca5e394)
