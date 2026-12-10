import os

import numpy as np

from exceptions import DataSaveError


class DataLoader:
    """Saves the prepared arrays and the scaling values to the output folder."""

    def __init__(self, config):
        self.config = config

    def save(self, split):
        output_dir = self.config["output_dir"]
        data_path = os.path.join(output_dir, "training_data.npz")
        scaler_path = os.path.join(output_dir, "scaler.npz")

        try:
            os.makedirs(output_dir, exist_ok=True)

            np.savez_compressed(
                data_path,
                X_train=split["X_train"].astype("float32"),
                y_train=split["y_train"],
                X_val=split["X_val"].astype("float32"),
                y_val=split["y_val"],
                X_test=split["X_test"].astype("float32"),
                y_test=split["y_test"],
            )

            np.savez(
                scaler_path,
                mean=split["mean"],
                std=split["std"],
                features=np.array(self.config["features"]),
            )
        except OSError as error:
            raise DataSaveError(f"Could not save data to {output_dir}: {error}")

        return data_path, scaler_path