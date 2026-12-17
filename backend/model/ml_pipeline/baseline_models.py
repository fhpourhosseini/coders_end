import json
import os

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from tensorflow import keras

with open("backend/model/ml_pipeline/pipeline_config.json", encoding="utf-8") as file:
    pipeline_config = json.load(file)

output_dir = pipeline_config["output_dir"]

data = np.load(os.path.join(output_dir, "training_data.npz"))
scaler = np.load(os.path.join(output_dir, "scaler.npz"))
features = scaler["features"].tolist()

X_train = data["X_train"]
y_train = data["y_train"]
X_val = data["X_val"]
y_val = data["y_val"]

print(f"Features: {features}")
print(f"Fire share in validation: {y_val.mean():.3f}")

results = []

humidity_index = features.index("rf_mittel")
mean_humidity = X_val[:, :, humidity_index].mean(axis=1)
rule_score = -mean_humidity
results.append(["rule: low mean humidity", roc_auc_score(y_val, rule_score), average_precision_score(y_val, rule_score)])

X_train_flat = X_train.reshape(len(X_train), -1)
X_val_flat = X_val.reshape(len(X_val), -1)
logistic_model = LogisticRegression(class_weight="balanced", max_iter=1000)
logistic_model.fit(X_train_flat, y_train)
logistic_score = logistic_model.predict_proba(X_val_flat)[:, 1]
results.append(["logistic regression", roc_auc_score(y_val, logistic_score), average_precision_score(y_val, logistic_score)])

boosting_model = HistGradientBoostingClassifier(class_weight="balanced", random_state=42)
boosting_model.fit(X_train_flat, y_train)
boosting_score = boosting_model.predict_proba(X_val_flat)[:, 1]
results.append(["gradient boosting", roc_auc_score(y_val, boosting_score), average_precision_score(y_val, boosting_score)])

lstm_model = keras.models.load_model(os.path.join(output_dir, "lstm_small.keras"))
lstm_score = lstm_model.predict(X_val, verbose=0)[:, 0]
results.append(["lstm_small", roc_auc_score(y_val, lstm_score), average_precision_score(y_val, lstm_score)])

print()
for name, roc, pr in results:
    print(f"{name:25s} val_roc_auc {roc:.3f}   val_pr_auc {pr:.3f}")

rows = []
for name, roc, pr in results:
    row = {
        "feature_set": pipeline_config["active_feature_set"],
        "remove_overlap": pipeline_config["remove_overlapping_controls"],
        "model": name,
        "val_roc_auc": round(roc, 3),
        "val_pr_auc": round(pr, 3),
    }
    rows.append(row)
baseline_table = pd.DataFrame(rows)

log_dir = pipeline_config["log_dir"]
os.makedirs(log_dir, exist_ok=True)
baseline_path = os.path.join(log_dir, "baseline_results.csv")
if os.path.exists(baseline_path):
    baseline_table.to_csv(baseline_path, mode="a", header=False, index=False)
else:
    baseline_table.to_csv(baseline_path, index=False)
print(f"\nSaved to {baseline_path}")