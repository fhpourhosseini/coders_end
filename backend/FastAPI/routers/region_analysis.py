
import os
import uuid
import requests

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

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
    "forest_fire_analysis"
)


class AnalyseRequest(BaseModel):
    username: str
    bundesland: str


def airflow_request(method, endpoint, **kwargs):

    url = f"{AIRFLOW_API_URL}{endpoint}"

    try:
        response = requests.request(
            method,
            url,
            auth=(AIRFLOW_USER, AIRFLOW_PASS),
            timeout=30,
            **kwargs
        )

        response.raise_for_status()
        return response

    except requests.exceptions.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Airflow-Verbindungsfehler: {str(exc)}"
        )


# --------------------------------
# ANALYSE STARTEN
# --------------------------------

@router.post("/start")
def start_analysis(request: AnalyseRequest):

    run_id = f"manual__{uuid.uuid4().hex}"

    payload = {
        "dag_run_id": run_id,
        "conf": {
            "username": request.username,
            "bundesland": request.bundesland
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
def get_analysis_status(job_id: str):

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
