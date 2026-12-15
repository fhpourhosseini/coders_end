BEGIN;
CREATE TABLE IF NOT EXISTS public.klima_data (
    id SERIAL UNIQUE,
    obs_date DATE NOT NULL,
    "time" TIMESTAMPTZ NOT NULL,
    station INTEGER NOT NULL REFERENCES public.klima_stations(station_id) ON DELETE CASCADE,
    substation INTEGER NULL REFERENCES public.klima_stations(station_id) ON DELETE SET NULL,    
    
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
       
    -- Composite Primary Key to avoid duplicate station-date downloads
    CONSTRAINT pk_klima_data PRIMARY KEY (station, obs_date)
);

-- Index to speed up lookups by physical sensor (substation)
CREATE INDEX IF NOT EXISTS idx_klima_data_substation 
ON public.klima_data (substation);
-- Indexes for fast joins
CREATE INDEX IF NOT EXISTS idx_klima_data_date ON public.klima_data(obs_date);
CREATE INDEX IF NOT EXISTS idx_klima_data_station_date ON public.klima_data(station, obs_date);

CREATE OR REPLACE VIEW public.v_wildfires_klima_series AS
SELECT 
    -- Wildfire identifiers & coordinates
    w.objid AS serie_id,
    ROW_NUMBER() OVER ( PARTITION BY w.objid ORDER BY wsd.before_date ASC) AS serial_number,
    wsd.before_date AS obs_date,
    w.longitude AS fire_lon,
    w.latitude AS fire_lat,   
    st.altitude AS st_alt, 
    -- Weather observations from public.klima_data
    kd.tl_ii,
    kd.tlmax,
    kd.tl_mittel,
    kd.vvbft_ii,
    kd.vv_mittel,
    kd.rf_ii,
    kd.rf_mittel,
    kd.rr_iii,
    COALESCE(kd.shneu_manu, kd.sh_manu, kd.sh) AS sh_combined,
    kd.p_mittel
FROM 
    public.wildfires w
INNER JOIN 
    public.wildfire_station_dates wsd 
    ON w.objid = wsd.objid
LEFT JOIN 
    public.klima_data kd 
    ON wsd.station_id = kd.station 
    AND wsd.before_date = kd.obs_date
LEFT JOIN 
    public.klima_stations st
    ON kd.station = st.station_id;

COMMIT;