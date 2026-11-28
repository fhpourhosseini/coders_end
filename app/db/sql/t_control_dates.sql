DROP TABLE IF EXISTS public.control_date_station_pairs_2;

-- create the output table
CREATE TABLE public.control_date_station_pairs_2 (
    id serial NOT NULL,
    valid_control_date date NOT NULL,
    station_id integer NOT NULL REFERENCES public.klima_stations(station_id) ON DELETE CASCADE,
    gemeinde_id integer NOT NULL REFERENCES public.gemeinde(gemeinde_id) ON DELETE CASCADE,
    st_rank integer,
    distance_km numeric(8, 2),
    prep_days_covered_by_station integer,
    api_request text,
    status character varying(20) DEFAULT 'pending'::character varying,
    PRIMARY KEY (valid_control_date, station_id) -- composite primary key
);

-- populate the table using gemeinde_station_mapping + 10-day stepping logic
WITH 
mapped_wildfires AS (
    SELECT DISTINCT
        w.gemeinde_id,
        w.brand_date::date AS brand_date 
    FROM public.wildfires w             
    WHERE w.gemeinde_id IS NOT NULL
      AND w.brand_date IS NOT NULL
),

-- define the date boundaries based on wildfires
date_bounds AS (
    SELECT 
        (MIN(brand_date))::date AS min_date,
        (MAX(brand_date))::date AS max_date
    FROM mapped_wildfires
),

-- Expand active days for mapped Top-3 sts per gemeinde_id
active_station_days AS (
    SELECT 
        msm.gemeinde_id,
        gs::date AS calendar_date,
        COUNT(DISTINCT msm.station_id) AS active_station_count
    FROM public.gemeinde_station_mapping msm
    JOIN public.klima_stations ws 
        ON msm.station_id = ws.station_id
    CROSS JOIN date_bounds db
    CROSS JOIN LATERAL generate_series(
        GREATEST(ws.valid_from::date, db.min_date),
        LEAST(ws.valid_to::date, db.max_date),
        INTERVAL '1 day'
    ) AS gs
    WHERE msm.rank <= 3
      AND ws.type = 'COMBINED'
      AND ws.valid_from::date <= db.max_date 
      AND ws.valid_to::date >= db.min_date
    GROUP BY msm.gemeinde_id, gs::date
),

-- expand into 29-day blocked windows [T-14 to T+14] per gemeinde_id
blocked_venue_days AS (
    SELECT DISTINCT
        me.gemeinde_id,
        gs::date AS blocked_date,
        1 AS is_blocked
    FROM mapped_wildfires me
    CROSS JOIN LATERAL generate_series(
        me.brand_date - INTERVAL '14 days',
        me.brand_date + INTERVAL '14 days',
        INTERVAL '1 day'
    ) AS gs
),

-- build the Daily Master Grid (Only for municipalities present in gemeinde_station_mapping)
valid_municipalities AS (
    SELECT DISTINCT gemeinde_id FROM active_station_days
),
master_grid AS (
    SELECT 
        vm.gemeinde_id,
        gs::date AS calendar_date,
        CASE WHEN COALESCE(asd.active_station_count, 0) >= 1 THEN 1 ELSE 0 END AS has_station,
        COALESCE(bvd.is_blocked, 0) AS is_blocked
    FROM valid_municipalities vm
    CROSS JOIN date_bounds db
    CROSS JOIN LATERAL generate_series(db.min_date, db.max_date, INTERVAL '1 day') AS gs
    LEFT JOIN active_station_days asd 
        ON vm.gemeinde_id = asd.gemeinde_id AND gs::date = asd.calendar_date
    LEFT JOIN blocked_venue_days bvd 
        ON vm.gemeinde_id = bvd.gemeinde_id AND gs::date = bvd.blocked_date
),

-- apply Rolling Window Checks per gemeinde_id
window_evaluations AS (
    SELECT 
        gemeinde_id,
        calendar_date AS candidate_brand_date,
        SUM(is_blocked) OVER (
            PARTITION BY gemeinde_id 
            ORDER BY calendar_date 
            ROWS BETWEEN 14 PRECEDING AND 14 FOLLOWING
        ) AS blocked_days_in_29d_window,
        COUNT(*) OVER (
            PARTITION BY gemeinde_id 
            ORDER BY calendar_date 
            ROWS BETWEEN 14 PRECEDING AND 14 FOLLOWING
        ) AS total_days_in_29d_window,
        SUM(has_station) OVER (
            PARTITION BY gemeinde_id 
            ORDER BY calendar_date 
            ROWS BETWEEN 14 PRECEDING AND 1 PRECEDING
        ) AS st_ready_days_in_14d_prep
    FROM master_grid
),

-- generate the +10 Day Stepping Calendar
stepped_calendar AS (
    SELECT gs::date AS step_date
    FROM date_bounds db
    CROSS JOIN LATERAL generate_series(
        db.min_date + INTERVAL '14 days',
        db.max_date - INTERVAL '14 days',
        INTERVAL '10 days'
    ) AS gs
),

-- isolate Control Dates aligned to the +10 day steps
control_dates AS (
    SELECT 
        we.gemeinde_id,
        we.candidate_brand_date AS valid_control_date
    FROM window_evaluations we
    JOIN stepped_calendar sc 
        ON we.candidate_brand_date = sc.step_date
    WHERE we.total_days_in_29d_window = 29
      AND we.blocked_days_in_29d_window = 0
      AND we.st_ready_days_in_14d_prep = 14
)

-- pair each valid_control_date with its eligible mapped station_ids
INSERT INTO public.control_date_station_pairs_2 (
    valid_control_date, 
    station_id, 
    gemeinde_id,
    st_rank,
    distance_km,
    prep_days_covered_by_station
)
SELECT 
    fe.valid_control_date,
    msm.station_id,
    (ARRAY_AGG(fe.gemeinde_id ORDER BY msm.rank ASC, msm.distance_km ASC))[1] AS gemeinde_id,
    MIN(msm.rank) AS st_rank,
    MIN(msm.distance_km) AS distance_km,
    MAX(
        LEAST(ws.valid_to::date, (fe.valid_control_date - INTERVAL '1 day')::date) 
        - GREATEST(ws.valid_from::date, (fe.valid_control_date - INTERVAL '14 days')::date) 
        + 1
    ) AS prep_days_covered_by_station
FROM control_dates fe
JOIN public.gemeinde_station_mapping msm 
    ON fe.gemeinde_id = msm.gemeinde_id
   AND msm.rank <= 3
JOIN public.klima_stations ws 
    ON msm.station_id = ws.station_id
   AND ws.type = 'COMBINED'
   AND ws.valid_from::date <= (fe.valid_control_date - INTERVAL '1 day')::date
   AND ws.valid_to::date >= (fe.valid_control_date - INTERVAL '14 days')::date
GROUP BY fe.valid_control_date, msm.station_id
ORDER BY fe.valid_control_date, msm.station_id;

-- Indexes for queue processing and lookups
CREATE INDEX idx_control_dates_status ON public.control_date_station_pairs_2 (status);
CREATE INDEX idx_control_dates_id ON public.control_date_station_pairs_2 (id);
CREATE INDEX idx_control_dates_muni ON public.control_date_station_pairs_2 (gemeinde_id);

-- control
SELECT 
    st_rank,
    COUNT(*) AS total_pairs,
    COUNT(*) FILTER (WHERE prep_days_covered_by_station = 14) AS full_14d_coverage_pairs,
    COUNT(*) FILTER (WHERE prep_days_covered_by_station < 14) AS partial_coverage_pairs
FROM public.control_date_station_pairs_2 
GROUP BY st_rank
ORDER BY st_rank;