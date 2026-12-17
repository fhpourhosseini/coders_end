import json
import os

import numpy as np
import pandas as pd
import requests
from tensorflow import keras

from exceptions import PipelineError, DataFileNotFoundError, DataValidationError

SCRIPT_FOLDER = os.path.dirname(os.path.abspath(__file__))


class FirePredictor:
    """Loads the final LSTM model and predicts the fire risk for weather stations."""

    def __init__(self, config_file="predict_config.json"):
        config_path = os.path.join(SCRIPT_FOLDER, config_file)
        with open(config_path, encoding="utf-8") as file:
            self.config = json.load(file)
        self.model = None
        self.mean = None
        self.std = None
        self.features = None

    def load(self):
        model_path = os.path.join(SCRIPT_FOLDER, self.config["model_file"])
        scaler_path = os.path.join(SCRIPT_FOLDER, self.config["scaler_file"])
        for path in [model_path, scaler_path]:
            if not os.path.exists(path):
                raise DataFileNotFoundError(f"File not found: {path}")

        self.model = keras.models.load_model(model_path)
        scaler = np.load(scaler_path)
        self.mean = scaler["mean"]
        self.std = scaler["std"]
        self.features = scaler["features"].tolist()

    def check_columns(self, weather_data):
        required_columns = [self.config["station_column"], self.config["date_column"]]
        for feature in self.features:
            required_columns.append(feature)
        missing_columns = []
        for column in required_columns:
            if column not in weather_data.columns:
                missing_columns.append(column)
        if len(missing_columns) > 0:
            raise DataValidationError(f"Missing columns: {missing_columns}")

    def prepare_station(self, station_data):
        window_days = self.config["window_days"]
        last_days = station_data.tail(window_days)
        if len(last_days) < window_days:
            return None

        dates = pd.to_datetime(last_days[self.config["date_column"]])
        days_covered = (dates.iloc[-1] - dates.iloc[0]).days + 1
        if days_covered != window_days:
            return None

        values = last_days[self.features].to_numpy(dtype="float32")
        if np.isnan(values).any():
            return None

        return (values - self.mean) / self.std

    def predict(self, weather_data, threshold=None):
        if self.model is None:
            self.load()
        if threshold is None:
            threshold = self.config["alarm_threshold"]

        self.check_columns(weather_data)
        station_column = self.config["station_column"]
        date_column = self.config["date_column"]

        data = weather_data.copy()
        for column in self.config["minus_one_to_zero"]:
            data.loc[data[column] == -1, column] = 0
        data = data.sort_values([station_column, date_column])

        station_ids = []
        sequences = []
        skipped_stations = []
        for station_id, station_data in data.groupby(station_column):
            sequence = self.prepare_station(station_data)
            if sequence is None:
                skipped_stations.append(station_id)
            else:
                station_ids.append(station_id)
                sequences.append(sequence)

        if len(sequences) == 0:
            raise DataValidationError("No station has 14 complete days of weather data.")

        X = np.array(sequences)
        risk = self.model.predict(X, verbose=0)[:, 0]

        result = pd.DataFrame({
            "station_id": station_ids,
            "risk_score": risk.round(3),
            "alarm": risk >= threshold,
        })
        return result, skipped_stations


def load_station_coordinates(url):
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        stations = response.json()["stations"]
    except (requests.RequestException, KeyError, ValueError):
        print("Warning: station coordinates could not be loaded.")
        return {}

    coordinates = {}
    for station in stations:
        coordinates[int(station["id"])] = (station.get("lat"), station.get("lon"))
    if len(coordinates) > 0:
        first_id = list(coordinates)[0]
        print(f"Loaded coordinates for {len(coordinates)} stations, e.g. {first_id}: {coordinates[first_id]}")
    return coordinates


def predict_for_airflow(weather_data, threshold=None):
    """Returns one result per station, ready to be saved in forest_fire_results_tb."""
    predictor = FirePredictor()
    result, skipped_stations = predictor.predict(weather_data, threshold)

    station_names = weather_data.groupby("station_id")["station_name"].first()
    coordinates = load_station_coordinates(predictor.config["station_metadata_url"])

    station_results = []
    for index in range(len(result)):
        station_id = int(result["station_id"].iloc[index])
        risk_score = float(result["risk_score"].iloc[index])
        latitude, longitude = coordinates.get(station_id, (None, None))
        station_results.append({
            "station_id": station_id,
            "station_name": station_names[station_id],
            "latitude": latitude,
            "longitude": longitude,
            "risk_percent": int(round(risk_score * 100)),
            "alarm": bool(result["alarm"].iloc[index]),
        })

    print(f"Predicted {len(station_results)} stations, skipped {len(skipped_stations)}: {skipped_stations}")
    return station_results


if __name__ == "__main__":
    try:
        predictor = FirePredictor()
        predictor.load()
        print(f"Features: {predictor.features}")

        dates = pd.date_range("2026-04-01", periods=14)
        dry_station = pd.DataFrame({
            "station_id": 1, "station_name": "Test dry", "datum": dates,
            "tlmax": 22.0, "tl_mittel": 14.0, "rf_ii": 25.0, "rf_mittel": 40.0,
            "rr_iii": -1.0, "vv_mittel": 3.0, "vvbft_ii": 3.0,
        })
        wet_station = pd.DataFrame({
            "station_id": 2, "station_name": "Test wet", "datum": dates,
            "tlmax": 12.0, "tl_mittel": 9.0, "rf_ii": 85.0, "rf_mittel": 90.0,
            "rr_iii": 8.0, "vv_mittel": 1.5, "vvbft_ii": 1.0,
        })
        short_station = dry_station.head(10).copy()
        short_station["station_id"] = 3
        test_data = pd.concat([dry_station, wet_station, short_station])

        result, skipped_stations = predictor.predict(test_data)
        print(result.to_string(index=False))
        print(f"Skipped stations (not 14 complete days): {skipped_stations}")

        print("\nTest of predict_for_airflow:")
        station_results = predict_for_airflow(test_data)
        for station in station_results:
            print(station)
    except PipelineError as error:
        print(f"Prediction failed: {error}")