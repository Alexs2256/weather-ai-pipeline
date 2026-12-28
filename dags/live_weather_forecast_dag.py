from airflow import DAG
from airflow.operators.python import PythonOperator
from datetime import datetime, timedelta
from plugins.weather_pipeline.extract_forecast import main as extract_forecast_main
from plugins.weather_pipeline.export_bq import main as export_bq_main
from airflow.operators.bash import BashOperator

default_args = {
    "owner": "alex",
    "retries": 1,
    'retry_delay': timedelta(minutes=5)
}

with DAG(
    dag_id="live_forecast_elt",
    start_date=datetime(2024, 1, 23),
    schedule="0 */6 * * *",
    catchup=False,
    default_args=default_args,

) as dag:

  extract_forecast = PythonOperator(
        task_id="extract_forecast",
        python_callable=extract_forecast_main,
    )
  
  export_bq = PythonOperator(
        task_id="export_bq",
        python_callable=export_bq_main,
    )
  
  dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=(
            "cd /app/dbt && /home/airflow/dbt_venv/bin/dbt --no-send-anonymous-usage-stats build "
            "--select source:weather_raw.live_forecasts stg_live_forecasts "
            "--profiles-dir /app/dbt --target-path /tmp/dbt_target --log-path /tmp/dbt_logs"
        ),
    )
  
  extract_forecast >> export_bq >> dbt_build 

