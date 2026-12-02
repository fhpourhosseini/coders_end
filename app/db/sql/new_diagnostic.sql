WITH pending AS (
    SELECT p.valid_control_date, p.station_id
    FROM public.control_date_station_pairs p
    INNER JOIN public.klima_stations s
        ON p.station_id = s.station_id
    LEFT JOIN public.klima_data_all_plus k
        ON p.station_id = k.station_id
       AND p.valid_control_date = k.control_date
    WHERE k.station_id IS NULL
),
daily_counts AS (
    SELECT valid_control_date, COUNT(*) AS stations_on_day
    FROM pending
    GROUP BY valid_control_date
),
station_counts AS (
    SELECT station_id, COUNT(*) AS days_for_station
    FROM pending
    GROUP BY station_id
),
bucket_14d AS (
    -- Group dates into 14-day buckets
    SELECT 
        FLOOR((valid_control_date - DATE '2000-01-01') / 14) AS bucket_id,
        MIN(valid_control_date) AS start_date,
        MAX(valid_control_date) AS end_date,
        COUNT(DISTINCT station_id) AS unique_stations,
        COUNT(*) AS useful_pairs
    FROM pending
    GROUP BY 1
)
SELECT
    (SELECT COUNT(*) FROM pending) AS total_pending_pairs,
    (SELECT COUNT(*) FROM daily_counts) AS unique_dates,
    (SELECT COUNT(*) FROM station_counts) AS unique_stations,
    (SELECT ROUND(AVG(stations_on_day), 1) FROM daily_counts) AS avg_stations_per_day,
    (SELECT MAX(stations_on_day) FROM daily_counts) AS max_stations_per_day,
    (SELECT ROUND(AVG(days_for_station), 1) FROM station_counts) AS avg_days_per_station,
    -- Estimate 1: 1 request per day (capped at 250 stations/URL)
    (SELECT SUM(CEIL(stations_on_day / 250.0)) FROM daily_counts) AS est_requests_1day_mode,
    -- Estimate 2: 14-day buckets (capped at 250 stations/URL & 1M datapoints)
    (SELECT SUM(
        GREATEST(
            CEIL(unique_stations / 250.0),
            CEIL((14.0 * 12 * unique_stations) / 1000000.0)
        )
    ) FROM bucket_14d) AS est_requests_14day_mode;
