{{ config(materialized='table') }}

-- One row per city and lead time.
--   bias = average error (positive: forecasts run too high)
--   mae  = average size of the error, ignoring direction
--   rmse = like mae, but large misses count more
-- Humidity is left out for now: OpenWeatherMap and Open-Meteo disagree by a
-- large margin in some readings, which needs checking before it is reported.

select
    city,
    lead_days,
    count(*) as pairs,

    round(avg(temperature_error_c), 2) as temperature_bias_c,
    round(avg(abs(temperature_error_c)), 2) as temperature_mae_c,
    round(sqrt(avg(pow(temperature_error_c, 2))), 2) as temperature_rmse_c,

    round(avg(pressure_error_hpa), 2) as pressure_bias_hpa,
    round(avg(abs(pressure_error_hpa)), 2) as pressure_mae_hpa,
    round(sqrt(avg(pow(pressure_error_hpa, 2))), 2) as pressure_rmse_hpa,

    round(avg(wind_speed_error_ms), 2) as wind_speed_bias_ms,
    round(avg(abs(wind_speed_error_ms)), 2) as wind_speed_mae_ms,
    round(sqrt(avg(pow(wind_speed_error_ms, 2))), 2) as wind_speed_rmse_ms
from {{ ref('int_forecast_vs_actual') }}
group by city, lead_days
