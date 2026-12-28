select
    -- One forecast = one city, one target hour, one lead time.
    concat(city, '|', cast(target_time as string)) as forecast_id,   
    city,
    target_time as target_at,
    temperature as temperature_c,
    humidity as humidity_pct,
    pressure as pressure_hpa,
    wind_speed as wind_speed_ms,
    round(wind_speed * 2.23694, 2) as wind_speed_mph,
    precipitation_mm
from {{ source('weather_raw', 'live_forecasts') }}