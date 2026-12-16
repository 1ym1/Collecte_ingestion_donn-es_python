"""Transformation staging -> integration pour les stations Vélib'.

Lit staging.velib_station_status_raw, garde la dernière version de chaque station,
et met à jour integration.velib_stations. Relançable : sans nouvelle donnée en
staging, le second lancement n'insère ni ne modifie aucune ligne.
"""
import os

import oracledb
from dotenv import load_dotenv

load_dotenv()

SOURCE = "velib-station-status"

DB = dict(
    user=os.environ["INTEGRATION_USER"],
    password=os.environ["INTEGRATION_PASSWORD"],
    dsn=os.environ["DB_DSN"],
)

MERGE_SQL = """
MERGE INTO velib_stations t
USING (
    SELECT station_id, num_bikes_available, num_docks_available,
           is_installed, is_renting, is_returning, last_reported
    FROM (
        SELECT j.*,
               ROW_NUMBER() OVER (
                   PARTITION BY j.station_id
                   ORDER BY j.last_reported DESC, r.ingested_at DESC, r.id DESC
               ) AS rn
        FROM staging.velib_station_status_raw r,
             JSON_TABLE(r.payload, '$' COLUMNS (
                 station_id           NUMBER PATH '$.station_id',
                 num_bikes_available  NUMBER PATH '$.num_bikes_available',
                 num_docks_available  NUMBER PATH '$.num_docks_available',
                 is_installed         NUMBER PATH '$.is_installed',
                 is_renting           NUMBER PATH '$.is_renting',
                 is_returning         NUMBER PATH '$.is_returning',
                 last_reported        NUMBER PATH '$.last_reported'
             )) j
        WHERE r.source = :source
    )
    WHERE rn = 1
) s
ON (t.station_id = s.station_id)
WHEN MATCHED THEN UPDATE SET
    t.num_bikes_available = s.num_bikes_available,
    t.num_docks_available = s.num_docks_available,
    t.is_installed        = s.is_installed,
    t.is_renting          = s.is_renting,
    t.is_returning        = s.is_returning,
    t.last_reported       = s.last_reported,
    t.last_reported_at    = TIMESTAMP '1970-01-01 00:00:00 +00:00'
                            + NUMTODSINTERVAL(s.last_reported, 'SECOND'),
    t.updated_at          = SYSTIMESTAMP
WHERE t.num_bikes_available <> s.num_bikes_available
   OR t.num_docks_available <> s.num_docks_available
   OR t.is_installed        <> s.is_installed
   OR t.is_renting          <> s.is_renting
   OR t.is_returning        <> s.is_returning
   OR t.last_reported       <> s.last_reported
WHEN NOT MATCHED THEN INSERT (
    station_id, num_bikes_available, num_docks_available,
    is_installed, is_renting, is_returning, last_reported, last_reported_at
) VALUES (
    s.station_id, s.num_bikes_available, s.num_docks_available,
    s.is_installed, s.is_renting, s.is_returning, s.last_reported,
    TIMESTAMP '1970-01-01 00:00:00 +00:00' + NUMTODSINTERVAL(s.last_reported, 'SECOND')
)
"""


def transform():
    """Lance le MERGE. Renvoie (insérées, mises à jour, total en table)."""
    with oracledb.connect(**DB) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM velib_stations")
            avant = cur.fetchone()[0]
            cur.execute(MERGE_SQL, source=SOURCE)
            touchees = cur.rowcount  # lignes insérées + lignes réellement modifiées
            cur.execute("SELECT count(*) FROM velib_stations")
            apres = cur.fetchone()[0]
        conn.commit()
    inserees = apres - avant
    return inserees, touchees - inserees, apres


if __name__ == "__main__":
    inserees, modifiees, total = transform()
    print(f"integration : {inserees} insérées, {modifiees} mises à jour, {total} stations au total")
