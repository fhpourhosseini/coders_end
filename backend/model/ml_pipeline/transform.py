import numpy as np

from exceptions import DataValidationError


class DataTransformer:
    """Cleans the data, builds LSTM sequences, splits by year and scales."""

    def __init__(self, config):
        self.config = config

    def replace_minus_one(self, data):
        data = data.copy()
        for column in self.config["minus_one_to_zero"]:
            data.loc[data[column] == -1, column] = 0
        return data

    def remove_overlapping_controls(self, data):
        if not self.config["remove_overlapping_controls"]:
            return data
        series_column = self.config["series_column"]
        label_column = self.config["label_column"]
        fingerprint_columns = self.config["fingerprint_columns"]

        fire_days = data.loc[data[label_column] == 1, fingerprint_columns].drop_duplicates()
        controls = data[data[label_column] == 0]
        matches = controls.merge(fire_days, on=fingerprint_columns)
        overlapping_series = matches[series_column].unique()

        data = data[~data[series_column].isin(overlapping_series)]
        print(f"    removed {len(overlapping_series)} control series that share days with a fire series")
        return data

    def sort_rows(self, data):
        data = data.sort_values([self.config["series_column"], self.config["day_column"]])
        data = data.reset_index(drop=True)
        return data

    def add_dry_days(self, data):
        threshold = self.config["dry_day_threshold"]
        days = data[self.config["day_column"]]
        rain = data["rr_iii"]
        counters = []
        count = 0
        for day, rain_value in zip(days, rain):
            if day == 1:
                count = 0
            if rain_value < threshold:
                count = count + 1
            else:
                count = 0
            counters.append(count)
        data["dry_days"] = counters
        return data

    def build_sequences(self, data):
        window_days = self.config["window_days"]
        features = self.config["features"]

        number_of_series = len(data) // window_days
        values = data[features].to_numpy()
        X = values.reshape(number_of_series, window_days, len(features))

        first_rows = data.iloc[::window_days]
        y = first_rows[self.config["label_column"]].to_numpy()
        years = first_rows[self.config["year_column"]].to_numpy()

        return X, y, years

    def split_by_year(self, X, y, years):
        train_end = self.config["train_end_year"]
        val_end = self.config["val_end_year"]

        train_mask = years <= train_end
        val_mask = (years > train_end) & (years <= val_end)
        test_mask = years > val_end

        split = {}
        split["X_train"] = X[train_mask]
        split["y_train"] = y[train_mask]
        split["X_val"] = X[val_mask]
        split["y_val"] = y[val_mask]
        split["X_test"] = X[test_mask]
        split["y_test"] = y[test_mask]

        for name in ["y_train", "y_val", "y_test"]:
            if len(split[name]) == 0:
                raise DataValidationError(f"{name} is empty. Check the split years in config.")

        return split

    def scale(self, split):
        mean = split["X_train"].mean(axis=(0, 1))
        std = split["X_train"].std(axis=(0, 1))

        split["X_train"] = (split["X_train"] - mean) / std
        split["X_val"] = (split["X_val"] - mean) / std
        split["X_test"] = (split["X_test"] - mean) / std

        split["mean"] = mean
        split["std"] = std
        return split

    def transform(self, data):
        data = self.replace_minus_one(data)
        data = self.remove_overlapping_controls(data)
        data = self.sort_rows(data)
        data = self.add_dry_days(data)
        X, y, years = self.build_sequences(data)
        split = self.split_by_year(X, y, years)
        split = self.scale(split)
        return split