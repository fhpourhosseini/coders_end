import pandas as pd

csv_path = "db/training/data/v_wildfires_mv06_full_14.zip"
columns = ["tl_ii", "rf_ii", "rr_iii"]

df = pd.read_csv(csv_path, usecols=columns)


print(df.describe())
print(df.isna().sum())