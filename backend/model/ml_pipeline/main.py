from pipeline_config import pipeline_config
from exceptions import PipelineError
from extract import DataExtractor
from transform import DataTransformer
from load import DataLoader


def run_pipeline():
    print("1/3 Extract: loading CSV ...")
    extractor = DataExtractor(pipeline_config)
    data = extractor.load_training_data()
    print(f"    {len(data)} rows loaded")

    print("2/3 Transform: cleaning, sequences, split, scaling ...")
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