"""Connexion Oracle et gestion des checkpoints."""
import os

import oracledb
from dotenv import load_dotenv

# Charge les variables du fichier .env (DB_USER, DB_PASSWORD, DB_DSN)
load_dotenv()


def get_connection():
    """Ouvre une connexion Oracle avec les identifiants du .env."""
    return oracledb.connect(
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        dsn=os.environ["DB_DSN"],
    )


def get_checkpoint(conn, connector):
    """Renvoie la position de reprise du connecteur, ou None s'il n'y en a pas."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT cursor_value FROM checkpoints WHERE connector = :1",
            [connector],
        )
        row = cur.fetchone()
    # Pas de ligne, ou cursor_value NULL : on repart du début
    return row[0] if row else None


def set_checkpoint(conn, connector, cursor_value):
    """Écrit la position de reprise (None = repartir du début) et commite."""
    with conn.cursor() as cur:
        # MERGE : met à jour la ligne du connecteur, ou la crée si absente
        cur.execute(
            """
            MERGE INTO checkpoints c
            USING (SELECT :1 AS connector, :2 AS cursor_value FROM dual) s
            ON (c.connector = s.connector)
            WHEN MATCHED THEN
                UPDATE SET c.cursor_value = s.cursor_value,
                           c.updated_at = SYSTIMESTAMP
            WHEN NOT MATCHED THEN
                INSERT (connector, cursor_value)
                VALUES (s.connector, s.cursor_value)
            """,
            [connector, cursor_value],
        )
    conn.commit()