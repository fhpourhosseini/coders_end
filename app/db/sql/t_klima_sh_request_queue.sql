CREATE TABLE public.klima_sh_request_queue AS
WITH qr AS (
    SELECT
        serie_id,
        obs_date,
        station_id
    FROM public.v_wildfires_klima_series
    WHERE sh IS NULL
)
SELECT
    ROW_NUMBER() OVER (ORDER BY station_id DESC, serie_id) AS id,
    serie_id,
    station_id,
    MIN(obs_date) AS start_date,
    MAX(obs_date) AS end_date,
    'https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d?'
    || 'parameters=sh&parameters=sh_manu&parameters=shneu_manu'
    || '&start=' || TO_CHAR(MIN(obs_date), 'YYYY-MM-DD') || 'T00%3A00%3A00'
    || '&end=' || TO_CHAR(MAX(obs_date), 'YYYY-MM-DD') || 'T00%3A00%3A00'
    || '&station_ids=' || station_id::TEXT
    || '&output_format=csv'
    || '&filename=geosphere.at_' || TO_CHAR(MAX(obs_date), 'YYYY-MM-DD') || '_' || station_id::TEXT || '_dataset.csv' AS request_url,
    FALSE AS is_fetched
FROM qr
GROUP BY serie_id, station_id
ORDER BY station_id DESC, serie_id;

ALTER TABLE public.klima_sh_request_queue
    ADD PRIMARY KEY (id);