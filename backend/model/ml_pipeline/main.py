import json

from exceptions import PipelineError
from extract import DataExtractor
from transform import DataTransformer
from load import DataLoader

with open("backend/model/ml_pipeline/pipeline_config.json", encoding="utf-8") as file:
    pipeline_config = json.load(file)

active_set = pipeline_config["active_feature_set"]
pipeline_config["features"] = pipeline_config["feature_sets"][active_set]


def run_pipeline():
    print(f"Feature set: {active_set} ({len(pipeline_config['features'])} features)")
    print(f"Remove overlapping controls: {pipeline_config['remove_overlapping_controls']}")

    print("1/3 Extract: loading CSV ...")
    extractor = DataExtractor(pipeline_config)
    data = extractor.load_training_data()
    print(f"    {len(data)} rows loaded")

    print("2/3 Transform: cleaning, features, sequences, split, scaling ...")
    transformer = DataTransformer(pipeline_config)
    split = transformer.transform(data)
    print(f"    train {split['X_train'].shape}, val {split['X_val'].shape}, test {split['X_test'].shape}")

    print("3/3 Load: saving arrays ...")
    loader = DataLoader(pipeline_config)
    data_path, scaler_path = loader.save(split)
    print(f"    saved to {data_path} and {scaler_path}")


if __name__ == "__main__":
    try:
        run_pipeline()
    except PipelineError as error:
        print(f"Pipeline failed: {error}")