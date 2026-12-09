"""Smoke test: the Airflow DAG imports cleanly and has the expected tasks.

No network or database access. Dummy env vars satisfy the settings module,
which validates required values at import time.
"""
import os

DUMMY_ENV = {
    "DB_HOST": "localhost",
    "DB_NAME": "test",
    "DB_USER": "test",
    "DB_PASSWORD": "test",
    "GEMINI_KEY": "dummy",
    "API_KEY": "dummy",
}
for _key, _value in DUMMY_ENV.items():
    os.environ.setdefault(_key, _value)

from airflow.models import DagBag  # noqa: E402


def test_weather_etl_dag_loads_with_four_tasks():
    dag_bag = DagBag(dag_folder="dags/weather_etl_dag.py", include_examples=False)

    assert dag_bag.import_errors == {}
    dag = dag_bag.get_dag("weather_etl")
    assert dag is not None
    assert len(dag.tasks) == 4
