import os

import pandas as pd

from exceptions import DataFileNotFoundError, DataValidationError


class DataExtractor:
    """Loads the training dataset (fire and control series) from a CSV file."""

    def __init__(self, config):
        self.config = config

    def load_training_data(self):
        path = self.config["csv_path"]
        if not os.path.exists(path):
            raise DataFileNotFoundError(f"Data file not found: {path}")
        data = pd.read_csv(path)
        if len(data) == 0:
            raise DataValidationError("Data file is empty.")
        self.check_columns(data)
        self.check_series_length(data)
        return data

    def check_columns(self, data):
        required_columns = [self.config["series_column"], self.config["label_column"],
                            self.config["day_column"], self.config["year_column"]]
        for feature in self.config["features"]:
            if feature not in self.config["derived_features"]:
                required_columns.append(feature)
        for column in self.config["fingerprint_columns"]:
            required_columns.append(column)
        required_columns.append("rr_iii")
        missing_columns = []
        for column in required_columns:
            if column not in data.columns:
                missing_columns.append(column)
        if len(missing_columns) > 0:
            raise DataValidationError(f"Missing columns: {missing_columns}")

    def check_series_length(self, data):
        days_per_series = data.groupby(self.config["series_column"]).size()
        wrong_series = days_per_series[days_per_series != self.config["window_days"]]
        if len(wrong_series) > 0:
            raise DataValidationError(
                f"{len(wrong_series)} series do not have {self.config['window_days']} days."
            )