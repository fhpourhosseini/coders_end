-- Store daily meteorological observations from GeoSphere Austria (klima-v2-1d)

CREATE TABLE IF NOT EXISTS public.klima_data_all (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    station_id INTEGER NOT NULL REFERENCES public.klima_stations(station_id) ON DELETE CASCADE,
    control_date DATE NOT NULL,
    
    -- Temperature (2m)
    tl_ii DOUBLE PRECISION NULL,          -- Air temperature at 13 UTC (°C)
    tlmax DOUBLE PRECISION NULL,          -- Daily maximum temperature (°C)
    tl_mittel DOUBLE PRECISION NULL,      -- Daily mean temperature (°C)
    
    -- Wind
    vvbft_ii SMALLINT NULL,               -- Wind force at 13 UTC (Beaufort)
    vv_mittel DOUBLE PRECISION NULL,      -- Daily mean wind speed (m/s)
    
    -- Relative Humidity
    rf_ii SMALLINT NULL,                  -- Relative humidity at 13 UTC (%)
    rf_mittel SMALLINT NULL,              -- Daily mean relative humidity (%)
    
    -- Precipitation & Snow (-1 = no precipitation / no snow, 0 = < 0.1 mm/cm)
    rr_iii DOUBLE PRECISION NULL,         -- 12h precipitation sum 06-18 UTC (mm)
    sh DOUBLE PRECISION NULL,             -- Total snow depth automatic (cm)
    sh_manu DOUBLE PRECISION NULL,        -- Total snow depth manual (cm)
    shneu_manu DOUBLE PRECISION NULL,     -- Fresh snow depth 24h manual (cm)
    
    -- Atmospheric Pressure
    p_mittel DOUBLE PRECISION NULL,       -- Daily mean air pressure (hPa)
    
    -- Metadata & Audit
    substation INTEGER NULL,              -- Original individual station ID from GeoSphere CSV
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Composite Unique Key to prevent duplicates and enable idempotent upserts
    CONSTRAINT uq_klima_data_all_station_date UNIQUE (station_id, control_date)
);

-- Indexes for fast temporal joins and ML feature window queries (e.g., 14-day lookbacks)
CREATE INDEX IF NOT EXISTS idx_klima_data_all_control_date ON public.klima_data_all(control_date);
CREATE INDEX IF NOT EXISTS idx_klima_data_all_station_date ON public.klima_data_all(station_id, control_date);


INSERT INTO public.klima_params_legende (code, units, name, description)
VALUES 
    (
        'sh_manu', 
        'cm', 
        'Gesamtschneehöhe, Handmessung', 
        'Gesamtschneehöhe, Handmessung zum Beobachtungstermin I (06 UTC), -1=kein Schnee'
    ),
    (
        'shneu_manu', 
        'cm', 
        'Neuschneehöhe, Handmessung', 
        'Neuschneehöhe, 24-Stundensumme, Handmessung zum Beobachtungstermin I (06 UTC), -1=kein Schnee'
    )
ON CONFLICT (code) DO UPDATE SET
    units = EXCLUDED.units,
    name = EXCLUDED.name,
    description = EXCLUDED.description;

CREATE OR REPLACE VIEW public.v_klima_data_all_stats
 AS
 SELECT v.column_name AS "column name",
    l.name,
    count(*) AS total_count,
    ROUND((COUNT(v.val)::NUMERIC * 100.0) / NULLIF(COUNT(*), 0), 2) AS pct_not_empty,
    count(v.val) AS count_not_empty,
    count(*) FILTER (WHERE v.val IS NULL) AS "count_NULL",    
    l.units,
    min(v.val) AS min_value,
    max(v.val) AS max_value,
    round(avg(v.val)::numeric, 4) AS avg_value
   FROM klima_data_all
     CROSS JOIN LATERAL ( VALUES 
	 ('tl_ii'::text,klima_data_all.tl_ii), ('tlmax'::text,klima_data_all.tlmax), ('tl_mittel'::text,klima_data_all.tl_mittel), 
	 ('vvbft_ii'::text,klima_data_all.vvbft_ii::double precision), ('vv_mittel'::text,klima_data_all.vv_mittel), 
	 ('rf_ii'::text,klima_data_all.rf_ii), 
	 ('rf_mittel'::text,klima_data_all.rf_mittel), ('rr_iii'::text,klima_data_all.rr_iii), 
	 ('sh'::text,klima_data_all.sh), ('sh_manu'::text,klima_data_all.sh_manu), ('shneu_manu'::text,klima_data_all.shneu_manu), 
	 ('p_mittel'::text,klima_data_all.p_mittel)) v(column_name, val)
     LEFT outer JOIN klima_params_legende l ON l.code::text = v.column_name
  GROUP BY v.column_name, l.name, l.units, l.description
  ORDER BY (array_position(ARRAY
  ['tl_ii'::text, 'tlmax'::text, 'tl_mittel'::text, 'vvbft_ii'::text, 'vv_mittel'::text, 'rf_ii'::text, 'rf_mittel'::text, 'rr_iii'::text, 'sh'::text, 
  'sh_manu'::text, 'shneu_manu'::text, 'p_mittel'::text], v.column_name));

DROP VIEW public.v_klima_data_all_not_null;

CREATE OR REPLACE VIEW public.v_klima_data_all_not_null
 AS
 SELECT id,
    k.station_id,s.altitude AS station_altitude,
    control_date,EXTRACT(YEAR FROM control_date)::INTEGER AS year,
    tl_ii,
    tlmax,
    tl_mittel,
    vvbft_ii,
    vv_mittel,
    rf_ii,
    rf_mittel,
    rr_iii,
    COALESCE(shneu_manu, sh_manu, sh) AS sh_combined,
    p_mittel
   FROM klima_data_all k
   LEFT JOIN public.klima_stations s
    ON s.station_id = k.station_id
  WHERE tl_ii IS NOT NULL AND tlmax IS NOT NULL AND tl_mittel IS NOT NULL AND vvbft_ii IS NOT NULL AND vv_mittel IS NOT NULL AND rf_ii IS NOT NULL AND rf_mittel IS NOT NULL AND rr_iii IS NOT NULL AND COALESCE(shneu_manu, sh_manu, sh) IS NOT NULL AND p_mittel IS NOT NULL;

DROP TABLE IF EXISTS public.klima_data_all_plus;

CREATE TABLE IF NOT EXISTS public.klima_data_all_plus
(
    id bigint NOT NULL GENERATED ALWAYS AS IDENTITY ( INCREMENT 1 START 1 MINVALUE 1 MAXVALUE 9223372036854775807 CACHE 1 ),
    station_id integer NOT NULL,
    control_date date NOT NULL,
    tl_ii double precision,
    tlmax double precision,
    tl_mittel double precision,
    vvbft_ii smallint,
    vv_mittel double precision,
    rf_ii smallint,
    rf_mittel smallint,
    rr_iii double precision,
    sh double precision,
    sh_manu double precision,
    shneu_manu double precision,
    p_mittel double precision,
    substation integer,
    created_at timestamp with time zone NOT NULL DEFAULT now(),
    CONSTRAINT klima_data_all_plus_pkey PRIMARY KEY (id),
    CONSTRAINT uq_klima_data_all_plus_station_date UNIQUE (station_id, control_date),
    CONSTRAINT klima_data_all_plus_station_id_fkey FOREIGN KEY (station_id)
        REFERENCES public.klima_stations (station_id) MATCH SIMPLE
        ON UPDATE NO ACTION
        ON DELETE CASCADE
);

-- Index: idx_klima_data_all_plus_control_date

-- DROP INDEX IF EXISTS public.idx_klima_data_all_plus_control_date;

CREATE INDEX IF NOT EXISTS idx_klima_data_all_plus_control_date
    ON public.klima_data_all_plus USING btree
    (control_date ASC NULLS LAST)
;
-- Index: idx_klima_data_all_plus_station_date

-- DROP INDEX IF EXISTS public.idx_klima_data_all_plus_station_date;

CREATE INDEX IF NOT EXISTS idx_klima_data_all_plus_station_date
    ON public.klima_data_all_plus USING btree
    (station_id ASC NULLS LAST, control_date ASC NULLS LAST)
;

CREATE OR REPLACE VIEW public.v_klima_data_all_plus_stats
 AS
 SELECT v.column_name AS "column name",
    l.name,
    count(*) AS total_count,
    ROUND((COUNT(v.val)::NUMERIC * 100.0) / NULLIF(COUNT(*), 0), 2) AS pct_not_empty,
    count(v.val) AS count_not_empty,
    count(*) FILTER (WHERE v.val IS NULL) AS "count_NULL",    
    l.units,
    min(v.val) AS min_value,
    max(v.val) AS max_value,
    round(avg(v.val)::numeric, 4) AS avg_value
   FROM klima_data_all_plus
     CROSS JOIN LATERAL ( VALUES 
	 ('tl_ii'::text,klima_data_all_plus.tl_ii), ('tlmax'::text,klima_data_all_plus.tlmax), ('tl_mittel'::text,klima_data_all_plus.tl_mittel), 
	 ('vvbft_ii'::text,klima_data_all_plus.vvbft_ii::double precision), ('vv_mittel'::text,klima_data_all_plus.vv_mittel), 
	 ('rf_ii'::text,klima_data_all_plus.rf_ii), 
	 ('rf_mittel'::text,klima_data_all_plus.rf_mittel), ('rr_iii'::text,klima_data_all_plus.rr_iii), 
	 ('sh'::text,klima_data_all_plus.sh), ('sh_manu'::text,klima_data_all_plus.sh_manu), ('shneu_manu'::text,klima_data_all_plus.shneu_manu), 
	 ('p_mittel'::text,klima_data_all_plus.p_mittel)) v(column_name, val)
     LEFT outer JOIN klima_params_legende l ON l.code::text = v.column_name
  GROUP BY v.column_name, l.name, l.units, l.description
  ORDER BY (array_position(ARRAY
  ['tl_ii'::text, 'tlmax'::text, 'tl_mittel'::text, 'vvbft_ii'::text, 'vv_mittel'::text, 'rf_ii'::text, 'rf_mittel'::text, 'rr_iii'::text, 'sh'::text, 
  'sh_manu'::text, 'shneu_manu'::text, 'p_mittel'::text], v.column_name));

CREATE OR REPLACE VIEW public.v_klima_data_all_plus_not_null
 AS
 SELECT k.id,
    k.station_id,
    s.altitude AS station_altitude,
    k.control_date,
    
    EXTRACT(YEAR FROM k.control_date)::INTEGER AS year,
    tl_ii,
    tlmax,
    tl_mittel,
    vvbft_ii,
    vv_mittel,
    rf_ii,
    rf_mittel,
    rr_iii,
    COALESCE(shneu_manu, sh_manu, sh) AS sh_combined,
    p_mittel
   FROM klima_data_all_plus k
   LEFT JOIN public.klima_stations s
    ON s.station_id = k.station_id
  WHERE k.tl_ii IS NOT NULL
  AND k.tlmax IS NOT NULL
  AND k.tl_mittel IS NOT NULL
  AND k.vvbft_ii IS NOT NULL
  AND k.vv_mittel IS NOT NULL
  AND k.rf_ii IS NOT NULL
  AND k.rf_mittel IS NOT NULL
  AND k.rr_iii IS NOT NULL
  AND COALESCE(shneu_manu, sh_manu, sh) IS NOT NULL
  AND k.p_mittel IS NOT NULL;