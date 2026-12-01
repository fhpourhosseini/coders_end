-- create the target table 
CREATE TABLE IF NOT EXISTS public.nowildfire_station_dates
(
    id serial NOT NULL,
    gemeinde_id integer NOT NULL,
    before_control_date date NOT NULL,
    station_id integer NOT NULL,
    api_request text,
    status character varying(20) DEFAULT 'pending'::character varying,
    CONSTRAINT nowildfire_station_dates_pkey PRIMARY KEY (id),
    CONSTRAINT unique_nowildfire_before_st UNIQUE (before_control_date, station_id)
);

CREATE INDEX IF NOT EXISTS idx_nowildfire_status ON public.nowildfire_station_dates (status);
CREATE INDEX IF NOT EXISTS idx_nowildfire_gemeinde ON public.nowildfire_station_dates (gemeinde_id);

-- populate the table
WITH expanded_prep_days AS (
    SELECT 
        f.gemeinde_id AS gemeinde_id,
        gs::date AS before_control_date,
        f.station_id,
        f.st_rank,
        f.distance_km
    FROM public.control_date_station_pairs_2 f
    JOIN public.klima_stations ws 
        ON f.station_id = ws.station_id
    CROSS JOIN LATERAL generate_series(
        (f.valid_control_date - INTERVAL '14 days')::date,
        (f.valid_control_date - INTERVAL '1 day')::date,
        INTERVAL '1 day'
    ) AS gs
    -- Strictly keep only days where the shop was active
    WHERE gs::date >= ws.valid_from::date
      AND gs::date <= ws.valid_to::date
),
deduplicated_days AS (
    -- Deduplicate in case two control windows overlap on the same (before_control_date, station_id)
    SELECT 
        (ARRAY_AGG(gemeinde_id ORDER BY st_rank ASC, distance_km ASC))[1] AS gemeinde_id,
        before_control_date,
        station_id
    FROM expanded_prep_days
    GROUP BY before_control_date, station_id
)
INSERT INTO public.nowildfire_station_dates (
    gemeinde_id,
    before_control_date,
    station_id
)
SELECT 
    gemeinde_id,
    before_control_date,
    station_id
FROM deduplicated_days
-- Order from newest year/date (2026 -> 2025 -> 2024...) so lowest 'id' values are processed first
ORDER BY 
    EXTRACT(YEAR FROM before_control_date) DESC,
    before_control_date DESC,
    station_id ASC
ON CONFLICT (before_control_date, station_id) DO NOTHING;

DROP TABLE IF EXISTS public.klima_data_nowildfire;

CREATE TABLE IF NOT EXISTS public.klima_data_nowildfire
(
    id serial NOT NULL,
    obs_date date NOT NULL,
    "time" timestamp with time zone NOT NULL,
    station integer NOT NULL,
    substation integer,
    tl_ii double precision,
    tlmax double precision,
    tl_mittel double precision,
    vvbft_ii smallint,
    vv_mittel double precision,
    rfb_ii double precision,
    rfb_mittel double precision,
    rf_ii double precision,
    rf_mittel double precision,
    rr_iii double precision,
    sh double precision,
    p_mittel double precision,
    CONSTRAINT pk_klima_data_nowf PRIMARY KEY (station, obs_date),
    CONSTRAINT klima_data_nowf_id_key UNIQUE (id),
    CONSTRAINT klima_data_nowf_station_fkey FOREIGN KEY (station)
        REFERENCES public.klima_stations (station_id) MATCH SIMPLE
        ON UPDATE NO ACTION
        ON DELETE CASCADE,
    CONSTRAINT klima_data_nowf_substation_fkey FOREIGN KEY (substation)
        REFERENCES public.klima_stations (station_id) MATCH SIMPLE
        ON UPDATE NO ACTION
        ON DELETE SET NULL
)

-- control
 SELECT 
    (SELECT COUNT(*) FROM public.nowildfire_station_dates) AS actual_request_dates,
    (
        SELECT COUNT(DISTINCT (gs::date, f.station_id))
        FROM public.control_date_station_pairs_2 f
        JOIN public.klima_stations ws ON f.station_id = ws.station_id
        CROSS JOIN LATERAL generate_series(
            (f.valid_control_date - 14),
            (f.valid_control_date - 1),
            INTERVAL '1 day'
        ) AS gs
        WHERE gs::date >= ws.valid_from::date
          AND gs::date <= ws.valid_to::date
    ) AS expected_unique_request_dates;

    -- 1. Because control_dates advances every 10 days (T and T + 10), their 14-day preparation windows overlap by 4 days ([T-14, T-1] overlaps with [T-4, T+9] on days T-4, T-3, T-2, T-1).
	--  Without deduplication: 172,749 × 14 = 2,418,486 rows.
	--  With UNIQUE (before_control_date, station_id): Each consecutive +10 day step adds only 10 new unique dates (172,749 × 10 ≈ 1,727,490), which matches your actual 1,728,122 count.

ALTER TABLE public.klima_data_nowildfire
    ADD COLUMN IF NOT EXISTS sh_manu DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS shneu_manu DOUBLE PRECISION NULL;