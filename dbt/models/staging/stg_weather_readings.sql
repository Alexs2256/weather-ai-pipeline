with source as (

    select *
    from {{ source('weather_raw', 'readings') }}
    -- UTC. Includes 2026-10-13, excludes 2026-11-19.
    where `timestamp` >= timestamp('2026-10-13')
      and `timestamp` < timestamp('2026-11-19')

),

deduplicated as (

    -- Keep one row per city and timestamp.
    select *
    from source
    qualify row_number() over (
        partition by city, `timestamp`
        order by `timestamp`
    ) = 1

)

select
    concat(city, '|', cast(`timestamp` as string)) as reading_id,
    city,
    `timestamp` as recorded_at,
    temperature as temperature_c,
    humidity as humidity_pct,
    pressure as pressure_hpa,
    wind_speed as wind_speed_ms,
    round(wind_speed * 2.23694, 2) as wind_speed_mph,
    description as weather_description
from deduplicated
