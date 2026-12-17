import json
import os

import numpy as np
import pandas as pd
from tensorflow import keras

from exceptions import PipelineError, DataFileNotFoundError

with open("backend/model/ml_pipeline/pipeline_config.json", encoding="utf-8") as file:
    pipeline_config = json.load(file)

with open("backend/model/ml_pipeline/model_config.json", encoding="utf-8") as file:
    model_config = json.load(file)


class ModelTrainer:
    """Trains several LSTM variants, compares them on validation data and tests the best one."""

    def __init__(self, pipeline_config, model_config):
        self.pipeline_config = pipeline_config
        self.model_config = model_config
        self.model = None

    def load_data(self):
        data_path = os.path.join(self.pipeline_config["output_dir"], "training_data.npz")

        if not os.path.exists(data_path):
            raise DataFileNotFoundError(f"Run main.py first. File not found: {data_path}")

        data = np.load(data_path)
        return data

    def build_model(self, experiment, window_days, number_of_features):
        model = keras.Sequential()
        model.add(keras.Input(shape=(window_days, number_of_features)))

        units_list = experiment["lstm_units"]
        for index in range(len(units_list)):
            is_last_layer = index == len(units_list) - 1
            lstm_layer = keras.layers.LSTM(units_list[index], return_sequences=not is_last_layer)

            if experiment["bidirectional"]:
                lstm_layer = keras.layers.Bidirectional(lstm_layer)

            model.add(lstm_layer)
            model.add(keras.layers.Dropout(experiment["dropout"]))

        model.add(keras.layers.Dense(1, activation="sigmoid"))

        model.compile(
            optimizer="adam",
            loss="binary_crossentropy",
            metrics=[
                keras.metrics.AUC(name="roc_auc"),
                keras.metrics.AUC(curve="PR", name="pr_auc"),
                keras.metrics.Precision(name="precision"),
                keras.metrics.Recall(name="recall"),
            ],
        )
        return model

    def compute_class_weight(self, y_train):
        number_total = len(y_train)
        number_fires = y_train.sum()
        number_controls = number_total - number_fires

        class_weight = {
            0: number_total / (2 * number_controls),
            1: number_total / (2 * number_fires),
        }
        return class_weight

    def train(self, data, experiment):
        X_train = data["X_train"]
        y_train = data["y_train"]

        self.model = self.build_model(experiment, X_train.shape[1], X_train.shape[2])
        self.model.summary()

        class_weight = self.compute_class_weight(y_train)

        early_stopping = keras.callbacks.EarlyStopping(
            monitor="val_pr_auc",
            mode="max",
            patience=self.model_config["patience"],
            restore_best_weights=True,
        )

        history = self.model.fit(
            X_train,
            y_train,
            validation_data=(data["X_val"], data["y_val"]),
            epochs=self.model_config["epochs"],
            batch_size=self.model_config["batch_size"],
            class_weight=class_weight,
            callbacks=[early_stopping],
        )
        return history

    def evaluate_on_validation(self, data, name, experiment, history):
        scores = self.model.evaluate(data["X_val"], data["y_val"], return_dict=True, verbose=0)

        val_pr_auc_history = history.history["val_pr_auc"]
        best_epoch = val_pr_auc_history.index(max(val_pr_auc_history)) + 1

        row = {
            "feature_set": self.pipeline_config["active_feature_set"],
            "number_of_features": data["X_train"].shape[2],
            "remove_overlap": self.pipeline_config["remove_overlapping_controls"],
            "seed": self.model_config["random_seed"],
            "experiment": name,
            "lstm_units": str(experiment["lstm_units"]),
            "dropout": experiment["dropout"],
            "bidirectional": experiment["bidirectional"],
            "parameters": self.model.count_params(),
            "epochs_trained": len(history.history["loss"]),
            "best_epoch": best_epoch,
            "val_roc_auc": round(scores["roc_auc"], 3),
            "val_pr_auc": round(scores["pr_auc"], 3),
            "val_precision": round(scores["precision"], 3),
            "val_recall": round(scores["recall"], 3),
        }
        return row

    def save_model(self, name):
        model_path = os.path.join(self.pipeline_config["output_dir"], name + ".keras")
        self.model.save(model_path)
        return model_path

    def save_results(self, results):
        results_table = pd.DataFrame(results)

        results_path = os.path.join(self.pipeline_config["output_dir"], "results.csv")
        results_table.to_csv(results_path, index=False)

        log_dir = self.pipeline_config["log_dir"]
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "results_log.csv")
        if os.path.exists(log_path):
            results_table.to_csv(log_path, mode="a", header=False, index=False)
        else:
            results_table.to_csv(log_path, index=False)

        return results_table

    def evaluate_on_test(self, data, name):
        model_path = os.path.join(self.pipeline_config["output_dir"], name + ".keras")
        model = keras.models.load_model(model_path)

        scores = model.evaluate(data["X_test"], data["y_test"], return_dict=True, verbose=0)
        for metric in scores:
            print(f"test {metric}: {scores[metric]:.3f}")
        return scores


if __name__ == "__main__":
    try:
        trainer = ModelTrainer(pipeline_config, model_config)
        data = trainer.load_data()
        print(f"Feature set: {pipeline_config['active_feature_set']}, "
              f"remove overlap: {pipeline_config['remove_overlapping_controls']}")

        results = []
        for name in model_config["run_experiments"]:
            experiment = model_config["experiments"][name]
            print(f"\n=== Training {name} ===")

            keras.utils.set_random_seed(model_config["random_seed"])
            history = trainer.train(data, experiment)

            row = trainer.evaluate_on_validation(data, name, experiment, history)
            results.append(row)
            trainer.save_model(name)

        results_table = trainer.save_results(results)
        print("\n=== Validation results ===")
        print(results_table.to_string(index=False))

        if model_config["run_test"]:
            best_row = results_table.sort_values("val_pr_auc", ascending=False).iloc[0]
            best_name = best_row["experiment"]
            print(f"\n=== Best model on validation: {best_name} -> test set ===")
            trainer.evaluate_on_test(data, best_name)
        else:
            print("\nTest set skipped (run_test is false in model_config.json).")
    except PipelineError as error:
        print(f"Training failed: {error}")