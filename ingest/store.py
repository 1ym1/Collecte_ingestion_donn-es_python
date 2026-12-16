"""Insertion en staging : une ligne par objet, doublons comptés (ORA-00001)."""
import hashlib
import json

import oracledb

# Colonnes remplies par le script ; id et ingested_at sont gérés par Oracle
INSERT_SQL = """
    INSERT INTO coingecko_markets_raw
        (source, endpoint, external_id, run_id, payload, payload_hash)
    VALUES (:1, :2, :3, :4, :5, :6)
"""


def store(cur, items, source, endpoint, run_id):
    """Insère les objets avec le curseur fourni. Renvoie (inserees, doublons).

    Ne commite pas : c'est le connecteur qui commite page par page,
    puis écrit le checkpoint (commit d'abord, checkpoint ensuite).
    """
    inserees = 0
    doublons = 0
    for item in items:
        # Texte JSON stable (clés triées) : même objet = même hash
        raw = json.dumps(item, sort_keys=True)
        payload_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        external_id = str(item["id"])
        try:
            cur.execute(
                INSERT_SQL,
                [source, endpoint, external_id, run_id, raw, payload_hash],
            )
            inserees += 1
        except oracledb.IntegrityError as exc:
            # ORA-00001 : contrainte UNIQUE violée = doublon, on continue
            if "ORA-00001" not in str(exc):
                raise
            doublons += 1
    return inserees, doublons