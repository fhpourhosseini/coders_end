import io
import os
import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("FASTAPI_URL", "http://fastapi-container:8000"
) # ""http://localhost:8000" inside container-name


@st.cache_data
def convert_df_to_excel(df: pd.DataFrame) -> bytes:
    """Konvertiert einen DataFrame im Arbeitsspeicher in eine Excel-Datei (.xlsx)."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Alle_Wetterdaten")
    return output.getvalue()


def fetch_results_from_api(
    token: str, bundesland: str = None
) -> pd.DataFrame:
    """Lädt die Ergebnisse des angemeldeten Benutzers über die API."""

    params = {}

    if bundesland:
        params["bundesland"] = bundesland

    headers = {
        "Authorization": f"Bearer {token}"
    }

    resp = requests.get(
        f"{API_URL}/ergebnisse",
        params=params,
        headers=headers,
        timeout=10
    )

    resp.raise_for_status()
    data = resp.json()

    if not data:
        return pd.DataFrame()

    df = pd.DataFrame(data)

    if (
        "waldbrand_ja_nein" not in df.columns
        and "wahrscheinlichkeit_prozent" in df.columns
    ):
        df["waldbrand_ja_nein"] = df["wahrscheinlichkeit_prozent"].apply(
            lambda x: "Ja" if x >= 50 else "Nein"
        )

    if (
        "wahrscheinlichkeit_anzeige" not in df.columns
        and "wahrscheinlichkeit_prozent" in df.columns
    ):
        df["wahrscheinlichkeit_anzeige"] = df["wahrscheinlichkeit_prozent"].apply(
            lambda x: f"{x} %"
        )

    return df
