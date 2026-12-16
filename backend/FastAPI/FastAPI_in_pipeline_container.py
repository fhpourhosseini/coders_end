import os
from typing import Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor
import bcrypt
from routers import region_analysis
from auth import get_login_db_connection,create_access_token, get_current_user,JWT_EXPIRE_MINUTES


# --- Passwort-Helfer ---
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


# --- Datenbank-Verbindungen (getrennt nach DB) ---


def get_pipeline_db_connection():
    return psycopg2.connect(
        host="db-container",
        port="5432",
        database=os.getenv("PIPELINE_DB_NAME", "application_pipeline"),
        user=os.environ["STREAMLIT_CONNECTIONS_POSTGRESQL_USERNAME"],
        password=os.environ["STREAMLIT_CONNECTIONS_POSTGRESQL_PASSWORD"]
    )


# --- Tabellen beim Start der API in der jeweils richtigen DB anlegen ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Tabelle in login_db anlegen
    conn_login = get_login_db_connection()
    try:
        with conn_login.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users_tb (
                    id SERIAL PRIMARY KEY,
                    username VARCHAR(50) UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL
                );
            """)
            conn_login.commit()
    finally:
        conn_login.close()

    # 2. Tabellen in application-pipeline anlegen
    conn_pipeline = get_pipeline_db_connection()
    try:
        with conn_pipeline.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS forest_fire_results_tb (
                    id SERIAL PRIMARY KEY,
                    username VARCHAR(50),
                    user_id INTEGER,
                    bundesland VARCHAR(50),
                    gemeinde VARCHAR(100),
                    latitude DOUBLE PRECISION,
                    longitude DOUBLE PRECISION,
                    wahrscheinlichkeit_prozent INT,
                    abfrage_zeit TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            # Falls die Tabelle bereits existiert und user_id noch fehlt:
            cur.execute("""
                ALTER TABLE forest_fire_results_tb
                ADD COLUMN IF NOT EXISTS user_id INTEGER;
            """)

            # Index für die Benutzer-Historie:
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_history
                ON forest_fire_results_tb (user_id, abfrage_zeit DESC);
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS transformed_data_tb (
                id SERIAL PRIMARY KEY,
                bundesland VARCHAR(50) UNIQUE NOT NULL,
                daten_json JSONB,
                status VARCHAR(20)
    );
""")
            conn_pipeline.commit()
    finally:
        conn_pipeline.close()
    yield


app = FastAPI(lifespan=lifespan)

# Airflow- & KI-Pipeline-Endpunkte (/start und /status) einbinden
app.include_router(region_analysis.router)


# --- Datenmodelle ---
class UserAuth(BaseModel):
    username: str
    password: str

class ErgebnisCreate(BaseModel):
    #username: str
    bundesland: str
    gemeinde: str
    latitude: float
    longitude: float
    wahrscheinlichkeit_prozent: int


# --- Auth-Endpunkte (nutzen login_db) ---
@app.post("/register")
def register(user: UserAuth):
    conn = get_login_db_connection()
    hashed_pw = hash_password(user.password)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users_tb WHERE username = %s", (user.username,))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail="Nutzername existiert bereits")
            cur.execute(
                "INSERT INTO users_tb (username, password_hash) VALUES (%s, %s)",
                (user.username, hashed_pw)
            )
            conn.commit()
        return {"message": "Erfolgreich registriert"}
    finally:
        conn.close()

@app.post("/login")
def login(user: UserAuth):

    conn = get_login_db_connection()

    try:
        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT id, username, password_hash
                FROM users_tb
                WHERE username = %s
                """,
                (user.username,)
            )

            result = cur.fetchone()

            if not result or not verify_password(
                user.password,
                result[2]
            ):
                raise HTTPException(
                    status_code=401,
                    detail="Falscher Nutzername oder Kennwort"
                )

            user_id = result[0]
            username = result[1]

        # JWT erstellen
        access_token = create_access_token(
            user_id=user_id,
            username=username
        )

        return {
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": JWT_EXPIRE_MINUTES * 60,
            "user_id": user_id,
            "username": username
        }

    finally:
        conn.close()


# --- Ergebnis-Endpunkte (nutzen application_pipeline) ---
@app.post("/ergebnisse")
def save_ergebnis(daten: ErgebnisCreate,current_user=Depends(get_current_user) ):
    conn = get_pipeline_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO forest_fire_results_tb 
                (username, user_id, bundesland, gemeinde, latitude, longitude, wahrscheinlichkeit_prozent)
                VALUES (%s, %s, %s, %s, %s, %s,%s)
            """, (
                 current_user["username"], current_user["user_id"],daten.bundesland, daten.gemeinde,
                daten.latitude, daten.longitude, daten.wahrscheinlichkeit_prozent
            ))
            conn.commit()
        return {"message": "Ergebnis gespeichert"}
    finally:
        conn.close()



@app.get("/ergebnisse")
def get_ergebnisse(
    bundesland: Optional[str] = None,
    current_user=Depends(get_current_user)
):
    # Benutzer-ID aus dem geprüften JWT holen
    user_id = current_user["user_id"]

    conn = get_pipeline_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:

            if bundesland:
                cur.execute("""
                    SELECT
                        id,
                        bundesland,
                        gemeinde,
                        latitude,
                        longitude,
                        wahrscheinlichkeit_prozent,
                        abfrage_zeit
                    FROM forest_fire_results_tb
                    WHERE user_id = %s
                    AND bundesland = %s
                    ORDER BY abfrage_zeit DESC
                """, (user_id, bundesland))

            else:
                cur.execute("""
                    SELECT
                        id,
                        bundesland,
                        gemeinde,
                        latitude,
                        longitude,
                        wahrscheinlichkeit_prozent,
                        abfrage_zeit
                    FROM forest_fire_results_tb
                    WHERE user_id = %s
                    ORDER BY abfrage_zeit DESC
                """, (user_id,))

            rows = cur.fetchall()
            #---------------temporär----------
            print ("debug results")
            print("Benutzer:",current_user["username"])
            print("User_ID:", user_id)
            print("Anzahl Datensätze:", len(rows))
            for row in rows[:5]:
                print(dict(row))

            print("=====================================")
            for row in rows:
                prozent = row["wahrscheinlichkeit_prozent"]

                row["waldbrand_ja_nein"] = (
                    "🟨🟧⬛ Ja" if prozent >= 50 else "🟦 Nein"
                )

                row["wahrscheinlichkeit_anzeige"] = f"{prozent}%"

            return rows

    finally:
        conn.close()


    

