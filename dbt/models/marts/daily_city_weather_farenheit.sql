select
    city,
    temperature_c as temp_c,
    round((temperature_c * 1.8) + 32, 2) as temp_f,
    recorded_at
from {{ ref('stg_weather_readings') }}
