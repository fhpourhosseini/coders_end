# Modell in Airflow einbinden

Das Modell liefert pro Wetterstation im gewählten Bundesland einen Risiko-Index (0-100)
und ob er über der Alarm-Schwelle (Standard 50) liegt.
Es passt zur bestehenden Tabelle `forest_fire_results_tb` und zum Frontend:
pro Station wird eine Zeile gespeichert.

| Spalte                       | Inhalt                         |
|------------------------------|--------------------------------|
| `gemeinde`                   | Name der Wetterstation         |
| `latitude`, `longitude`      | Koordinaten der Station        |
| `wahrscheinlichkeit_prozent` | Risiko-Index 0-100             |

## 1. Aktuellen Stand von `dev` holen

```
git fetch
git merge origin/dev
```
Darin ist das Modell (Ordner `backend/model/ml_pipeline/`) enthalten.

## 2. `backend/rolling_pipeline/airflow-docker/docker-compose.yaml`

Im Block `x-airflow-common` die Zeile
```
  image: ${AIRFLOW_IMAGE_NAME:-apache/airflow:3.4.0}
```
ersetzen durch
```
  build:
    context: ../../model/ml_pipeline
    dockerfile: Dockerfile.airflow
```
und bei `volumes:` eine Zeile ergänzen:
```
    - ../../model/ml_pipeline:/opt/airflow/model:ro
```

## 3. `backend/rolling_pipeline/airflow-docker/dags/waldbrand_dag.py`

Die Task `predict_and_save` ersetzen durch:

```python
    @task
    def predict_and_save(payload: dict):
        import sys
        sys.path.append("/opt/airflow/model")
        from predict import predict_for_airflow

        conf = payload["conf"]
        df_bundesland = pd.DataFrame(payload["records"])

        user_id = conf.get("user_id")
        if user_id is None:
            raise ValueError("Keine user_id in dag_run.conf vorhanden!")
        user_id = int(user_id)

        station_results = predict_for_airflow(df_bundesland)

        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                for station in station_results:
                    cur.execute(
                        """
                        INSERT INTO forest_fire_results_tb (
                            user_id, username, bundesland, gemeinde,
                            latitude, longitude, wahrscheinlichkeit_prozent
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s);
                        """,
                        (
                            user_id,
                            conf.get("username"),
                            conf.get("bundesland"),
                            station["station_name"],
                            station["latitude"],
                            station["longitude"],
                            station["risk_percent"],
                        ),
                    )
                conn.commit()
            print(f"{len(station_results)} Stationen gespeichert.")
        finally:
            conn.close()
```

Die Funktion `run_ki_model_dummy` wird danach nicht mehr gebraucht.

## 4. Bauen und starten

Im Repo-Ordner:
```
docker compose up -d --build
```
Das erste Bauen dauert einige Minuten (TensorFlow).

## 5. Testen

Im Frontend ein Bundesland wählen und "Neue Analyse starten".
Erwartet: eine Zeile pro Station mit Risiko-Index, "Waldbrand ja/nein" und Punkte auf der Karte.

## Hinweise

- Stationen ohne vollständige 14 Tage oder mit fehlenden Werten werden übersprungen
  (im Airflow-Log: "skipped ...").
- Der Risiko-Index ist keine echte Wahrscheinlichkeit (Class Weights im Training),
  sondern ein Index. Beschriftung im Frontend ggf. anpassen, z. B. "Brandrisiko-Index"
  und "Station" statt "Gemeinde".
- Die Alarm-Schwelle 50 im Frontend (`helper.py`) entspricht `alarm_threshold` 0.5
  in `backend/model/ml_pipeline/predict_config.json`.
- Die Stations-Koordinaten werden bei jeder Analyse von GeoSphere geladen
  (dieselbe Metadaten-Adresse wie in `geosphere_sync.py`). Ist GeoSphere nicht
  erreichbar, läuft die Vorhersage trotzdem, nur ohne Kartenpunkte.