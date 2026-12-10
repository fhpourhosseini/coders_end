WITH fou AS (
    SELECT station_id, before_control_date AS date 
    FROM public.nowildfire_station_dates 
    INTERSECT 
    SELECT station_id, before_date AS date 
    FROM public.wildfire_station_dates
)
DELETE FROM public.nowildfire_station_dates AS del
USING fou
WHERE del.station_id = fou.station_id 
  AND del.before_control_date = fou.date;