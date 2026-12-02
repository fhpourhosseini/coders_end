CREATE MATERIALIZED VIEW wildfires_mat_view_01 AS
SELECT
    (CASE WHEN w.objid IS NOT NULL THEN 1 ELSE 0 END)  AS class_label,
	w.objid AS serie_id,
    row_number() OVER (PARTITION BY w.objid ORDER BY wsd.before_date) AS num,
	kd.year as y_r,
    kd.station_altitude AS st_alt,
    kd.tl_ii,
    kd.tlmax,
    kd.tl_mittel,
    kd.vvbft_ii,
    kd.vv_mittel,
    kd.rf_ii,
    kd.rf_mittel,
    kd.rr_iii,
    kd.sh_combined,
    kd.p_mittel
   FROM wildfires w
     JOIN wildfire_station_dates wsd ON w.objid = wsd.objid
     LEFT JOIN v_klima_data_all_not_null kd ON wsd.station_id = kd.station_id AND wsd.before_date = kd.control_date
union
SELECT
	ROW_NUMBER() OVER (ORDER BY nwsd.id) AS serie_id,
    0  AS class_label,
	
    row_number() OVER (PARTITION BY nwsd.id ORDER BY nwsd.before_control_date) AS num,
	kd.year as y_r,
    kd.station_altitude AS st_alt,
    kd.tl_ii,
    kd.tlmax,
    kd.tl_mittel,
    kd.vvbft_ii,
    kd.vv_mittel,
    kd.rf_ii,
    kd.rf_mittel,
    kd.rr_iii,
    kd.sh_combined,
    kd.p_mittel
   FROM nowildfire_station_dates nwsd 
     LEFT JOIN v_klima_data_all_not_null kd 
	 	ON nwsd.station_id = kd.station_id 
		 AND nwsd.before_control_date = kd.control_date;