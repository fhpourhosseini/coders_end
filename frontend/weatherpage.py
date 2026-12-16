import streamlit as st
import pandas as pd
import requests
import time
import os
from ui_css_component import render_styled_table
from helper import convert_df_to_excel, fetch_results_from_api


# ==========================================
# SEITENKONFIGURATION
# ==========================================

#st.set_page_config(
   # page_title="Waldbrandgefahr-Analyse",
   # layout="wide"
#)

API_URL = os.getenv("FASTAPI_URL", "http://fastapi-container:8000")


# ==========================================
# HILFSFUNKTIONEN
# ==========================================

def toggle_vollbild():
    st.session_state["tabelle_vollbild"] = not st.session_state.get(
        "tabelle_vollbild", False
    )

# ==========================================
# MODULARE ERGEBNISDARSTELLUNG
# ==========================================

def render_results_modular(df_data):
    """Zeigt die Ergebnisse wahlweise als Tabelle oder als Karte an."""

    if df_data.empty:
        st.warning("Keine Daten für die Anzeige vorhanden.")
        return


      


    # Obere Leiste: Links Darstellungsform, rechts Vollbild-Button
    col_radio, col_fullscreen = st.columns([4, 1])

    with col_radio:
        ansichts_modus = st.radio(
            "Darstellungsform wählen:",
            options=["📋 Tabelle", "🗺️ Interaktive Karte"],
            horizontal=True,
            label_visibility="collapsed"
        )

    with col_fullscreen:
        btn_label = (
            "↙️ Verkleinern"
            if st.session_state.get("tabelle_vollbild", False)
            else "↗️ Vollbild"
        )
        st.button(
            btn_label,
            on_click=toggle_vollbild,
            use_container_width=True
        )

    # ==========================================
    # TABELLENANSICHT
    # ==========================================

    if ansichts_modus == "📋 Tabelle":
        st.markdown("### 📋 Waldbrand-Ergebnisse")

        fixe_spalten = {
            "Bundesland": "bundesland"
        }

        optionale_spalten = {
            "Gemeinde": "gemeinde",
            "Breitengrad (Lat)": "latitude",
            "Längengrad (Lon)": "longitude",
            "Waldbrand (Ja/Nein)": "waldbrand_ja_nein",
            "KI-Wahrscheinlichkeit": "wahrscheinlichkeit_anzeige",
            "Zeitpunkt": "abfrage_zeit"
        }

        verfuegbare_fixe_spalten = {
            name: spalte
            for name, spalte in fixe_spalten.items()
            if spalte in df_data.columns
        }

        verfuegbare_optionale_spalten = {
            name: spalte
            for name, spalte in optionale_spalten.items()
            if spalte in df_data.columns
        }

        for spalte in verfuegbare_optionale_spalten.values():
            state_key = f"spaltenauswahl_{spalte}"
            if state_key not in st.session_state:
                st.session_state[state_key] = True

        _platzhalter, col_popup, col_csv, col_xlsx = st.columns([4, 1.5, 2, 2])

        with col_popup:
            with st.popover("⚙️ Spalten", use_container_width=True):
                st.write("**Spalten anzeigen:**")

                if verfuegbare_fixe_spalten:
                    st.caption("Bundesland ist fix eingeblendet.")

                for name, spalte in verfuegbare_optionale_spalten.items():
                    state_key = f"spaltenauswahl_{spalte}"
                    st.checkbox(name, key=state_key)

        ausgewaehlte_spalten = list(verfuegbare_fixe_spalten.values())

        for name, spalte in verfuegbare_optionale_spalten.items():
            state_key = f"spaltenauswahl_{spalte}"
            if st.session_state.get(state_key, True):
                ausgewaehlte_spalten.append(spalte)

        if not ausgewaehlte_spalten:
            st.info(
                "Es sind keine anzeigbaren Spalten vorhanden. "
                "Bitte prüfe die Daten aus der API."
            )
            return

        deutsche_namen = {
            "bundesland": "Bundesland",
            "gemeinde": "Gemeinde",
            "latitude": "Breitengrad (Lat)",
            "longitude": "Längengrad (Lon)",
            "waldbrand_ja_nein": "Waldbrand (Ja/Nein)",
            "wahrscheinlichkeit_anzeige": "KI-Wahrscheinlichkeit",
            "abfrage_zeit": "Zeitpunkt"
        }

        df_display = df_data[ausgewaehlte_spalten].copy()
        df_display.columns = [
            deutsche_namen.get(spalte, spalte)
            for spalte in ausgewaehlte_spalten
        ]

        csv_daten = df_display.to_csv(
            index=False,
            sep=";"
        ).encode("utf-8-sig")
         # Excel-Daten ebenfalls aus df_display generieren (mit deutschen Spaltennamen & Filter)
        excel_daten = convert_df_to_excel(df_display)

        with col_csv:
            st.download_button(
                label="📥 CSV herunterladen",
                data=csv_daten,
                file_name="Waldbrand_Analyse.csv",
                mime="text/csv",
                use_container_width=True
            )
        with col_xlsx:
            st.download_button(
                label="📊 Excel (.xlsx)",
                data=excel_daten,
                file_name="Waldbrand_Analyse.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )    

        render_styled_table(df_display)

    # ==========================================
    # KARTENANSICHT
    # ==========================================

    elif ansichts_modus == "🗺️ Interaktive Karte":
        try:
            benoetigte_spalten = ["latitude", "longitude"]
            fehlende_spalten = [
                spalte
                for spalte in benoetigte_spalten
                if spalte not in df_data.columns
            ]

            if fehlende_spalten:
                st.warning(
                    "Die Karte kann nicht angezeigt werden. "
                    "Es fehlen die Spalten: "
                    + ", ".join(fehlende_spalten)
                )
                return

            df_map = df_data[benoetigte_spalten].copy()
            df_map["latitude"] = pd.to_numeric(
                df_map["latitude"],
                errors="coerce"
            )
            df_map["longitude"] = pd.to_numeric(
                df_map["longitude"],
                errors="coerce"
            )
            df_map = df_map.dropna(subset=benoetigte_spalten)

            if df_map.empty:
                st.info(
                    "Es sind keine gültigen Koordinaten für die Karte vorhanden."
                )
                return

            st.caption("Die Punkte markieren die analysierten Gemeinden:")
            st.map(df_map)

        except Exception as map_err:
            st.error(f"Fehler bei der Kartendarstellung: {map_err}")


# ==========================================
# DASHBOARD
# ==========================================

def show_dashboard(username: str,token):

    # Session States initialisieren
    if "aktuelle_ansicht" not in st.session_state:
        st.session_state["aktuelle_ansicht"] = "wetter"

    if "ausgewaehltes_bundesland" not in st.session_state:
        st.session_state["ausgewaehltes_bundesland"] = None

    if "bereits_analysiert" not in st.session_state:
        st.session_state["bereits_analysiert"] = None
    # Bereits gestartete Airflow-Jobs merken
    if "analyse_jobs" not in st.session_state:
        st.session_state["analyse_jobs"] = {}    

    if "tabelle_vollbild" not in st.session_state:
        st.session_state["tabelle_vollbild"] = False

    # Sidebar
    with st.sidebar:
        st.write(f"👤 Eingeloggt als: **{username}**")

        if st.button(
            "Log out",
            type="secondary",
            use_container_width=True
        ):
            st.session_state["logged_in"] = False
            st.session_state["username"] = ""
            st.session_state["token"] = ""
            st.session_state["bereits_analysiert"] = None
            st.session_state["ausgewaehltes_bundesland"] = None
            st.session_state["tabelle_vollbild"] = False
            st.rerun()

        st.markdown("---")

    # Hauptlayout (Vollbild vs. 2 Spalten)
    if st.session_state["tabelle_vollbild"]:
        col_rechts = st.container()
        col_links = None
    else:
        col_links, col_rechts = st.columns([1, 2], gap="large")

    # Linke Seite: Steuerung (nur sichtbar, wenn nicht im Vollbild)
    if col_links is not None:
        with col_links:
            st.subheader("Steuerung")

            ansicht = st.radio(
                "Modus wählen:",
                options=[
                    "🔥 Aktuelle Analyse",
                    "⏳ Meine Historie"
                ],
                index=0 if st.session_state["aktuelle_ansicht"] == "wetter" else 1,
                label_visibility="collapsed"
            )

            st.session_state["aktuelle_ansicht"] = (
                "wetter"
                if ansicht == "🔥 Aktuelle Analyse"
                else "history"
            )

            st.markdown("---")

            if st.session_state["aktuelle_ansicht"] == "wetter":
                bundeslaender = [
                    "Wien", "Niederösterreich", "Oberösterreich",
                    "Steiermark", "Tirol", "Kärnten",
                    "Salzburg", "Vorarlberg", "Burgenland"
                ]

                auswahl = st.selectbox(
                    "Bundesland wählen, um Analyse zu starten:",
                    options=bundeslaender,
                    index=None,
                    placeholder="Bundesland auswählen..."
                )

                if auswahl:

                    st.session_state["ausgewaehltes_bundesland"] = auswahl

                    # Eindeutiger Schlüssel für Benutzer und Bundesland
                    job_key = f"{username}_{auswahl}"

                    # Bereits gespeicherten Job suchen
                    job_info = st.session_state["analyse_jobs"].get(job_key)

                    # Prüfen, ob ein Job bereits läuft
                    job_laeuft = (
                        job_info is not None
                        and job_info["status"] in ("queued", "running")
                    )

                    # Nur bei ausdrücklichem Klick einen neuen Job starten
                    if st.button(
                        "🔥 Neue Analyse starten",
                        disabled=job_laeuft,
                        use_container_width=True
                    ):

                        try:
                            start_resp = requests.post(
                                f"{API_URL}/start",
                                json={"bundesland": auswahl},
                                headers={
                                    "Authorization": f"Bearer {token}"
                                },
                                timeout=10
                            )

                            start_resp.raise_for_status()

                            job_id = start_resp.json()["job_id"]

                            # Job sofort im Session-State speichern
                            st.session_state["analyse_jobs"][job_key] = {
                                "job_id": job_id,
                                "status": "queued"
                            }

                            job_info = st.session_state["analyse_jobs"][job_key]

                        except requests.exceptions.RequestException as req_err:
                               fehler_detail = getattr(req_err.response, "text", "")
                               st.error(f"Fehler beim Starten der Analyse: {req_err} | Detail: {fehler_detail}")


                    # Vorhandenen Job weiterverfolgen
                                       
                    if job_info is not None:

                        job_id = job_info["job_id"]
                        st.write(f"Airflow-Job: `{job_id}`")

                        # Balken immer sichtbar machen (auch wenn Job schon fertig ist)
                        if job_info["status"] == "success":
                            st.progress(100, text="Analyse abgeschlossen (100 %)")
                            st.success(
                                "Diese Analyse wurde erfolgreich abgeschlossen."
                            )

                        elif job_info["status"] == "failed":
                            st.progress(0, text="Analyse fehlgeschlagen")
                            st.error(
                                "Die letzte Analyse ist fehlgeschlagen. "
                                "Du kannst eine neue starten."
                            )

                        else:
                            wartezeit_beginn = time.monotonic()
                            max_wartezeit = 600

                            progress_bar = st.progress(
                                10, text="Starte Airflow-Job..."
                            )
                            fortschritt = 10

                            with st.status(
                                f"Analyse für {auswahl} läuft...",
                                expanded=True,
                            ) as status:

                                try:
                                    while (
                                        time.monotonic() - wartezeit_beginn
                                        < max_wartezeit
                                    ):
                                        status_resp = requests.get(
                                            f"{API_URL}/status/{job_id}",
                                            headers={
                                                "Authorization": f"Bearer {token}"
                                            },
                                            timeout=10,
                                        )
                                        status_resp.raise_for_status()

                                        current_status = str(
                                            status_resp.json().get("status", "")
                                        ).lower()

                                        st.session_state["analyse_jobs"][job_key][
                                            "status"
                                        ] = current_status

                                        if current_status == "success":
                                            progress_bar.progress(
                                                100,
                                                text="Analyse abgeschlossen (100 %)",
                                            )
                                            st.session_state[
                                                "bereits_analysiert"
                                            ] = auswahl
                                            status.update(
                                                label="Analyse erfolgreich abgeschlossen!",
                                                state="complete",
                                                expanded=False,
                                            )
                                            st.rerun()  # Lädt rechts sofort die neuen Ergebnisse!

                                        elif current_status == "failed":
                                            progress_bar.progress(
                                                0, text="Analyse fehlgeschlagen"
                                            )
                                            status.update(
                                                label="Analyse fehlgeschlagen!",
                                                state="error",
                                            )
                                            st.error(
                                                "Die Airflow-Pipeline ist fehlgeschlagen."
                                            )
                                            break

                                        elif current_status not in (
                                            "queued",
                                            "running",
                                        ):
                                            progress_bar.empty()
                                            status.update(
                                                label=f"Unbekannter Status: {current_status}",
                                                state="error",
                                            )
                                            st.error(
                                                f"Unerwarteter Airflow-Status: {current_status}"
                                            )
                                            break

                                        if current_status == "queued":
                                            fortschritt = min(35, fortschritt + 5)
                                            progress_bar.progress(
                                                fortschritt,
                                                text="Warte auf freien Worker...",
                                            )
                                        elif current_status == "running":
                                            fortschritt = min(
                                                90, max(45, fortschritt + 15)
                                            )
                                            progress_bar.progress(
                                                fortschritt,
                                                text="KI-Modell berechnet Risiko...",
                                            )

                                        status.update(
                                            label=f"Analyse läuft: {current_status}",
                                            state="running",
                                        )
                                        time.sleep(2)

                                    else:
                                        progress_bar.empty()
                                        status.update(
                                            label="Wartezeit überschritten",
                                            state="error",
                                        )
                                        st.warning(
                                            "Die Wartezeit von 10 Minuten ist überschritten."
                                        )

                                except requests.exceptions.RequestException as req_err:
                                    progress_bar.empty()
                                    status.update(
                                        label="Verbindungsfehler zur API",
                                        state="error",
                                    )
                                    st.error(
                                        f"Backend-API nicht erreichbar: {req_err}"
                                    )

    # ==========================================
    # RECHTE SEITE: ERGEBNISSE & HISTORIE
    # ==========================================
    with col_rechts:
        try:
            if st.session_state["aktuelle_ansicht"] == "wetter":
                gewaehltes_bl = st.session_state.get("ausgewaehltes_bundesland")

                if not gewaehltes_bl:
                    st.info(
                        "👈 Bitte wähle links ein Bundesland aus und starte eine Analyse."
                    )
                else:
                    df_results = fetch_results_from_api(
                        bundesland=gewaehltes_bl,
                        token=token,
                    )
                    if df_results.empty:
                        st.info(
                            f"Noch keine Ergebnisse für **{gewaehltes_bl}** vorhanden. "
                            "Klicke links auf **🔥 Neue Analyse starten**."
                        )
                    else:
                        render_results_modular(df_results)

            elif st.session_state["aktuelle_ansicht"] == "history":
                st.subheader("⏳ Meine bisherigen Analysen")
                df_history = fetch_results_from_api(
                    bundesland=None,
                    token=token,
                )
                if df_history.empty:
                    st.info("Du hast bisher noch keine Analysen durchgeführt.")
                else:
                    render_results_modular(df_history)

        except Exception as fetch_err:
            st.error(f"Fehler beim Laden der Ergebnisse: {fetch_err}")
