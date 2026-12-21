-- One row per forecast that has a matching reading.
-- A reading is matched to the forecast for the same city and the same hour.
-- Readings are fetched a few minutes after the hour (all within 15 minutes),
-- so recorded_at is rounded to the nearest hour before matching.
-- Errors are forecast minus actual: positive means the forecast was too high.

select
    f.forecast_id,
    r.reading_id,
    f.city,
    f.target_at,
    r.recorded_at,
    f.lead_days,

    f.temperature_c as forecast_temperature_c,
    r.temperature_c as actual_temperature_c,
    f.temperature_c - r.temperature_c as temperature_error_c,

    f.pressure_hpa as forecast_pressure_hpa,
    r.pressure_hpa as actual_pressure_hpa,
    f.pressure_hpa - r.pressure_hpa as pressure_error_hpa,

    f.wind_speed_ms as forecast_wind_speed_ms,
    r.wind_speed_ms as actual_wind_speed_ms,
    f.wind_speed_ms - r.wind_speed_ms as wind_speed_error_ms,

    f.humidity_pct as forecast_humidity_pct,
    r.humidity_pct as actual_humidity_pct,
    f.humidity_pct - r.humidity_pct as humidity_error_pct,

    f.precipitation_mm as forecast_precipitation_mm,
    r.weather_description as actual_weather_description
    
from {{ ref('stg_weather_forecasts') }} as f
inner join {{ ref('stg_weather_readings') }} as r
    on f.city = r.city
    and f.target_at = timestamp_trunc(timestamp_add(r.recorded_at, interval 30 minute), hour)
