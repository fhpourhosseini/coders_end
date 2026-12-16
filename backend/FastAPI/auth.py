# die Verbindung zur Login-Datenbank,
# die Erstellung eines JWT,
# die Überprüfung eines JWT,
# die Ermittlung des angemeldeten Benutzers.

import os
from datetime import datetime, timedelta, timezone

import jwt
import psycopg2

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials


# --------------------------------------------------
# 1. JWT-KONFIGURATION
# --------------------------------------------------

JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]

JWT_ALGORITHM = "HS256"

JWT_EXPIRE_MINUTES = int(
    os.getenv("JWT_EXPIRE_MINUTES", "60")
)


# --------------------------------------------------
# 2. BEARER-AUTHENTIFIZIERUNG
# --------------------------------------------------

security = HTTPBearer(auto_error=False)


# --------------------------------------------------
# 3. VERBINDUNG ZUR LOGIN-DATENBANK
# --------------------------------------------------

def get_login_db_connection():

    return psycopg2.connect(
        host="db-container",
        port="5432",
        database=os.getenv("LOGIN_DB_NAME", "login_db"),
        user=os.environ["STREAMLIT_CONNECTIONS_POSTGRESQL_USERNAME"],
        password=os.environ["STREAMLIT_CONNECTIONS_POSTGRESQL_PASSWORD"]
    )


# --------------------------------------------------
# 4. JWT-TOKEN ERSTELLEN
# --------------------------------------------------

def create_access_token(user_id: int, username: str) -> str:

    now = datetime.now(timezone.utc)

    expire = now + timedelta(
        minutes=JWT_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(user_id),
        "username": username,
        "iat": now,
        "exp": expire
    }

    token = jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )

    return token


# --------------------------------------------------
# 5. JWT-TOKEN PRÜFEN UND BENUTZER ERMITTELN
# --------------------------------------------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):

    # Prüfen, ob überhaupt ein Token mitgesendet wurde

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentifizierung erforderlich",
            headers={"WWW-Authenticate": "Bearer"}
        )

    token = credentials.credentials

    # Token entschlüsseln und Signatur sowie Ablauf prüfen

    try:

        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM]
        )

        user_id = int(payload["sub"])

    except (jwt.PyJWTError, KeyError, TypeError, ValueError):

        raise HTTPException(
            status_code=401,
            detail="Ungültiges oder abgelaufenes Token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Benutzer anhand seiner ID in der Login-Datenbank suchen

    conn = get_login_db_connection()

    try:

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT id, username
                FROM users_tb
                WHERE id = %s
                """,
                (user_id,)
            )

            user = cur.fetchone()

    finally:
        conn.close()

    # Prüfen, ob der Benutzer noch existiert

    if user is None:

        raise HTTPException(
            status_code=401,
            detail="Benutzer existiert nicht mehr",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Benutzerinformationen zurückgeben

    return {
        "user_id": user[0],
        "username": user[1]
    }
