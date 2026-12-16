
import os
import uuid
import requests
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from datetime import datetime, timezone
from auth import get_current_user
router = APIRouter()

# Airflow-Konfiguration
AIRFLOW_API_URL = os.getenv(
    "AIRFLOW_API_URL",
    "http://airflow-apiserver:8081/api/v2"
)

AIRFLOW_USER = os.getenv("AIRFLOW_USER", "airflow")
AIRFLOW_PASS = os.getenv("AIRFLOW_PASS", "airflow")

# Name deiner Airflow-DAG
DAG_ID = os.getenv(
    "AIRFLOW_DAG_ID",
    "waldbrand_14d_pipeline"
)


class AnalyseRequest(BaseModel):
    #username: str
    bundesland: str



# --------------------------------------------------
# AIRFLOW-AUTHENTIFIZIERUNG
# --------------------------------------------------

def get_airflow_token():
    # Die Basisadresse ohne /api/v2 (ergibt http://airflow-apiserver:8081)
    airflow_base_url = AIRFLOW_API_URL.removesuffix("/api/v2")

    # 1. Versuch: Standard Airflow 3 Token-Endpunkt (/auth/token)
    response = requests.post(
        f"{airflow_base_url}/auth/token",
        json={
            "username": AIRFLOW_USER,
            "password": AIRFLOW_PASS
        },
        timeout=30
    )

    # 2. Versuch: Falls FabAuthManager einen 404 liefert, den FAB-Endpunkt nutzen
    if response.status_code == 404:
        response = requests.post(
            f"{AIRFLOW_API_URL}/security/token",
            json={
                "username": AIRFLOW_USER,
                "password": AIRFLOW_PASS
            },
            timeout=30
        )

    response.raise_for_status()

    # JWT aus der Antwort auslesen
    return response.json()["access_token"]




# --------------------------------------------------
# AIRFLOW-API-AUFRUFE
# --------------------------------------------------

def airflow_request(method, endpoint, **kwargs):

    url = f"{AIRFLOW_API_URL}{endpoint}"

    try:

        # Zuerst Airflow-JWT beschaffen
        token = get_airflow_token()

        # Authorization-Header mit Bearer-Token erstellen
        headers = kwargs.pop("headers", {})

        headers["Authorization"] = f"Bearer {token}"

        # Anfrage an die Airflow-API senden
        response = requests.request(
            method,
            url,
            headers=headers,
            timeout=30,
            **kwargs
        )
        print("Airflow HTTP-Status:", response.status_code, flush=True)
        print("Airflow Antwort:", response.text[:2000], flush=True)

        response.raise_for_status()

        return response

   
    except requests.exceptions.HTTPError as exc:

        # Airflow hat geantwortet, aber einen Fehlerstatus geliefert.
        status = exc.response.status_code if exc.response is not None else "unbekannt"

        detail = exc.response.text if exc.response is not None else str(exc)

        raise HTTPException(
            status_code=502,
            detail=f"Airflow-API meldet HTTP {status}: {detail}"
        )

    except requests.exceptions.RequestException as exc:

        # Hier landen beispielsweise Verbindungs- und Timeoutfehler.
        raise HTTPException(
            status_code=502,
            detail=f"Airflow-Verbindungsfehler: {str(exc)}"
        )


# --------------------------------
# ANALYSE STARTEN
# --------------------------------

@router.post("/start")
def start_analysis(request: AnalyseRequest, current_user = Depends(get_current_user) ):

    run_id = f"manual__{uuid.uuid4().hex}"

    payload = {
        "dag_run_id": run_id,

        "logical_date": datetime.now(timezone.utc).isoformat(),

        "conf": {
            "username": current_user["username"],
            "bundesland": request.bundesland,
            "user_id": current_user["user_id"]
        }
    }


    response = airflow_request(
        "POST",
        f"/dags/{DAG_ID}/dagRuns",
        json=payload
    )

    data = response.json()

    return {
        "job_id": data["dag_run_id"],
        "dag_id": DAG_ID,
        "status": data.get("state", "queued"),
        "message": "Analyse wurde an Airflow übergeben."
    }


# --------------------------------
# ANALYSE-STATUS ABFRAGEN
# --------------------------------

@router.get("/status/{job_id}")
def get_analysis_status(job_id: str, current_user = Depends(get_current_user)):

    response = airflow_request(
        "GET",
        f"/dags/{DAG_ID}/dagRuns/{job_id}"
    )

    data = response.json()

    return {
        "job_id": job_id,
        "status": data.get("state", "unknown"),
        "dag_id": DAG_ID
    }
