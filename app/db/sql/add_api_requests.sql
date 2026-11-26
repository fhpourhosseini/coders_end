UPDATE public.cds.valid_control_date _station_pairs
SET api_request = 
    'https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d'
    || '?parameters=tl_ii&parameters=tlmax&parameters=vvbft_ii&parameters=rfb_ii'
    || '&parameters=rf_ii&parameters=rf_mittel&parameters=rr_iii&parameters=sh'
    || '&parameters=p_mittel&parameters=rfb_mittel&parameters=tl_mittel&parameters=vv_mittel'
    || '&start=' || TO_CHAR(valid_cds.valid_control_date , 'YYYY-MM-DD') || 'T00%3A00%3A00'
    || '&end=' || TO_CHAR(valid_cds.valid_control_date , 'YYYY-MM-DD') || 'T00%3A00%3A00'
    || '&station_ids=' || station_id::TEXT
    || '&output_format=csv'
    || '&filename=geosphere.at_' || TO_CHAR(valid_cds.valid_control_date , 'YYYY-MM-DD') || '_' || station_id::TEXT || '_dataset.csv';

 DROP VIEW public.v_nowildfires_intervals;

CREATE OR REPLACE VIEW public.v_nowildfires_intervals
 AS
 SELECT 
    cds.valid_control_date  as control_date ,
    gemeinde_name as gemeinde, cds.state as bundesland, cds.station_id,
    ks.lon as st_lon,
    ks.lat as st_lat,
    ks.altitude as st_alt,
    (cds.valid_control_date  - '14 days'::interval)::date AS period_before_start,
    (cds.valid_control_date  - '1 day'::interval)::date AS period_before_end,
    (cds.valid_control_date  + '1 day'::interval)::date AS period_after_start,
    (cds.valid_control_date  + '15 days'::interval)::date AS period_after_end,
    (cds.valid_control_date  + '15 days'::interval)::date - (cds.valid_control_date  + '1 day'::interval)::date AS period_after_days,
    (cds.valid_control_date  - '1 day'::interval)::date - (cds.valid_control_date  - '14 days'::interval)::date AS period_before_days
   FROM public.control_date_station_pairs cds
   join public.klima_stations ks on ks.station_id = cds.station_id;