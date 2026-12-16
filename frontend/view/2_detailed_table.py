
import pandas as pd
import streamlit as st
from helper import convert_df_to_excel, fetch_results_from_api


# ==========================================
# SEITENKONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Vollständige Wetterdaten",
    layout="wide"
)


# ==========================================
# LOGIN-PRÜFUNG
# ==========================================

if not st.session_state.get("logged_in", False):
    st.warning("Bitte melde dich zuerst auf der Hauptseite an.")
    st.stop()

username = st.session_state.get("username", "")
token = st.session_state.get("token", "")

st.title("🌦️ Vollständige Wetterdaten & KI-Ergebnisse")
st.caption(
    f"Angemeldet als **{username}** | "
    "Gesamtansicht aller Datenbank-Spalten"
)


# ==========================================
# FILTER & DATENABRUF
# ==========================================

bundeslaender = [
    "Alle Bundesländer",
    "Wien",
    "Niederösterreich",
    "Oberösterreich",
    "Steiermark",
    "Tirol",
    "Kärnten",
    "Salzburg",
    "Vorarlberg",
    "Burgenland"
]

col_filter, _platzhalter, col_csv, col_xlsx = st.columns([3, 3, 2, 2])

with col_filter:
    auswahl_bl = st.selectbox(
        "Nach Bundesland filtern:",
        bundeslaender
    )

bundesland_param = (
    None if auswahl_bl == "Alle Bundesländer"
    else auswahl_bl
)


# ==========================================
# DATEN ÜBER FASTAPI ABRUFEN
# ==========================================

try:
    if not token:
        st.error("Kein Anmeldetoken vorhanden. Bitte erneut anmelden.")
        st.stop()

    df_vollstaendig = fetch_results_from_api(
        token=token,
        bundesland=bundesland_param
    )

except Exception as e:
    st.error(f"Fehler beim Laden der Daten aus der API: {e}")
    st.stop()


if df_vollstaendig.empty:
    st.info("Für diese Auswahl sind noch keine Datensätze vorhanden.")
    st.stop()


# ==========================================
# SPALTENAUFBEREITUNG
# ==========================================

spalten_mapping = {
    "bundesland": "Bundesland",
    "gemeinde": "Gemeinde",
    "latitude": "Breitengrad (Lat)",
    "longitude": "Längengrad (Lon)",
    "waldbrand_ja_nein": "Waldbrand (Ja/Nein)",
    "wahrscheinlichkeit_prozent": "Wahrscheinlichkeit (%)",
    "wahrscheinlichkeit_anzeige": "KI-Wahrscheinlichkeit",
    "abfrage_zeit": "Zeitpunkt",
}

df_export = df_vollstaendig.copy()

df_export.columns = [
    spalten_mapping.get(col, col)
    for col in df_export.columns
]


# ==========================================
# DOWNLOAD-BUTTONS (CSV & EXCEL)
# ==========================================

csv_daten = df_export.to_csv(
    index=False,
    sep=";"
).encode("utf-8-sig")

excel_daten = convert_df_to_excel(df_export)


with col_csv:
    st.write("")

    st.download_button(
        label="📥 CSV (Alle Spalten)",
        data=csv_daten,
        file_name=f"Wetterdaten_Komplett_{auswahl_bl}.csv",
        mime="text/csv",
        use_container_width=True,
    )


with col_xlsx:
    st.write("")

    st.download_button(
        label="📊 Excel (.xlsx)",
        data=excel_daten,
        file_name=f"Wetterdaten_Komplett_{auswahl_bl}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )


# ==========================================
# VOLLSTÄNDIGE TABELLE ANZEIGEN
# ==========================================

st.markdown(
    f"**Angezeigte Datensätze:** {len(df_export)} | "
    f"**Spalten:** {len(df_export.columns)}"
)

st.dataframe(
    df_export,
    use_container_width=True,
    hide_index=True
)
