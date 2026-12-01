DROP VIEW IF EXISTS public.v_klima_data_stats;

CREATE VIEW public.v_klima_data_stats AS
SELECT
    v.column_name AS "column name",
    l.name,      
    COUNT(*) AS "total_count",
    COUNT(*) FILTER (WHERE v.val IS NULL) AS "count_NULL",COUNT(v.val) AS "count_not_empty",
    l.units,  
    MIN(v.val) AS "min_value",
    MAX(v.val) AS "max_value",
    ROUND(AVG(v.val)::NUMERIC, 4) AS "avg_value"    
FROM public.klima_data
CROSS JOIN LATERAL (
    VALUES
        ('tl_ii',      tl_ii::DOUBLE PRECISION),
        ('tlmax',      tlmax::DOUBLE PRECISION),
        ('tl_mittel',  tl_mittel::DOUBLE PRECISION),
        ('vvbft_ii',   vvbft_ii::DOUBLE PRECISION),
        ('vv_mittel',  vv_mittel::DOUBLE PRECISION),
        ('rfb_ii',     rfb_ii::DOUBLE PRECISION),
        ('rfb_mittel', rfb_mittel::DOUBLE PRECISION),
        ('rf_ii',      rf_ii::DOUBLE PRECISION),
        ('rf_mittel',  rf_mittel::DOUBLE PRECISION),
        ('rr_iii',     rr_iii::DOUBLE PRECISION),
        ('sh',         sh::DOUBLE PRECISION),
        ('p_mittel',   p_mittel::DOUBLE PRECISION)
) AS v(column_name, val)
LEFT JOIN public.klima_params_legende l
    ON l.code = v.column_name
GROUP BY
    v.column_name,
    l.name,
    l.units,
    l.description
ORDER BY ARRAY_POSITION(
    ARRAY[
        'tl_ii', 'tlmax', 'tl_mittel',
        'vvbft_ii', 'vv_mittel',
        'rfb_ii', 'rfb_mittel', 'rf_ii', 'rf_mittel',
        'rr_iii', 'sh', 'p_mittel'
    ],
    v.column_name
);

with qr as (
SELECT
    serie_id,
    obs_date,
    station_id
FROM public.v_wildfires_klima_series
WHERE sh IS NULL
ORDER BY station_id desc, serie_id )
select serie_id,
    station_id, min(    obs_date), max(  obs_date), 
	'https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d?' 
	|| 'parameters=sh&parameters=sh_manu&parameters=shneu_manu'
	|| '&start=' || TO_CHAR(min(    obs_date), 'YYYY-MM-DD') || 'T00%3A00%3A00'
    || '&end=' || TO_CHAR(max(  obs_date), 'YYYY-MM-DD') || 'T00%3A00%3A00'
	|| '&station_ids=' || station_id::TEXT
    || '&output_format=csv' || '&filename=geosphere.at_' || TO_CHAR(max(  obs_date), 'YYYY-MM-DD') || '_' || station_id::TEXT || '_dataset.csv' AS request_url
from qr group by  serie_id,    station_id