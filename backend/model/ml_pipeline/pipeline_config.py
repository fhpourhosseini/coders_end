pipeline_config = {
    "csv_path": "db/training/data/v_wildfires_mv06_full_14.zip",

    "series_column": "serie_id",
    "label_column": "class_label",
    "day_column": "num",
    "year_column": "y_r",

    "window_days": 14,
    "features": [
        "tl_ii", "tlmax", "tl_mittel",
        "rf_ii", "rf_mittel",
        "rr_iii",
        "vv_mittel", "vvbft_ii",
    ],
    "minus_one_to_zero": ["rr_iii"],

    "train_end_year": 2018,
    "val_end_year": 2021,

    "experiments": {
        "lstm_small": {"lstm_units": [32], "dropout": 0.2, "bidirectional": False},
        "lstm_stacked": {"lstm_units": [64, 32], "dropout": 0.3, "bidirectional": False},
        "lstm_bidirectional": {"lstm_units": [32], "dropout": 0.2, "bidirectional": True},
    },
    "epochs": 50,
    "batch_size": 256,
    "patience": 5,
    "random_seed": 42,

    "output_dir": "backend/model/ml_pipeline/output",
}