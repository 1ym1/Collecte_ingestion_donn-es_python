import hashlib, json, os, time, uuid
from datetime import datetime, timezone
import oracledb, requests
from dotenv import load_dotenv

load_dotenv()

SOURCE = "velib-station-status"
URL = "https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole/station_status.json"

DB = dict(
    user=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    dsn=os.environ["DB_DSN"],
)


def fetch():
    """Appelle l'API et renvoie la liste des stations (sans connaître la base)."""
    resp = requests.get(URL, timeout=10)
    resp.raise_for_status()  # 4xx / 5xx -> exception : on ne stocke pas une erreur
    return resp.json()["data"]["stations"]


def _est_entier(v):
    """Vrai pour un vrai entier JSON (ni booléen, ni décimal, ni texte)."""
    return isinstance(v, int) and not isinstance(v, bool)


def validate(item):
    """Renvoie None si la station est valide, sinon la raison du rejet (la première).

    Ne connaît ni l'API ni la base : prend un objet, répond ok ou raison.
    """
    # R0 : l'objet doit être un dictionnaire
    if not isinstance(item, dict):
        return f"R0 objet non conforme (attendu : objet JSON) : {type(item).__name__}"
    # R1 : champ obligatoire
    sid = item.get("station_id")
    if sid is None or str(sid).strip() == "":
        return "R1 station_id manquant ou vide"
    # R2 : types
    for champ in ("num_bikes_available", "num_docks_available", "last_reported"):
        if not _est_entier(item.get(champ)):
            return f"R2 {champ} n'est pas un entier : {item.get(champ)!r}"
    # R3 : bornes
    for champ in ("num_bikes_available", "num_docks_available"):
        if item[champ] < 0:
            return f"R3 {champ} négatif : {item[champ]}"
    if not (0 < item["last_reported"] <= time.time() + 300):
        return f"R3 last_reported hors bornes : {item['last_reported']}"
    # R4 : valeurs permises (entiers 0 ou 1 uniquement)
    for champ in ("is_installed", "is_renting", "is_returning"):
        val = item.get(champ)
        if not _est_entier(val) or val not in (0, 1):
            return f"R4 {champ} doit valoir 0 ou 1 : {val!r}"
    return None


def split(items):
    """Sépare les objets en (valides, rejetées). Rejetées : liste de (objet, raison)."""
    valides, rejetees = [], []
    for item in items:
        raison = validate(item)
        if raison is None:
            valides.append(item)
        else:
            rejetees.append((item, raison))
    return valides, rejetees


def store(items, run_id):
    """Insère chaque station valide dans velib_station_status_raw. Ne crée aucune table."""
    inserees, doublons = 0, 0
    with oracledb.connect(**DB) as conn:
        with conn.cursor() as cur:
            for item in items:
                external_id = str(item["station_id"])
                raw = json.dumps(item, sort_keys=True)
                payload_hash = hashlib.sha256(raw.encode()).hexdigest()
                try:
                    cur.execute(
                        "INSERT INTO velib_station_status_raw "
                        "(source, endpoint, external_id, run_id, payload, payload_hash) "
                        "VALUES (:1, :2, :3, :4, :5, :6)",
                        [SOURCE, URL, external_id, run_id, raw, payload_hash],
                    )
                    inserees += 1
                except oracledb.IntegrityError as e:
                    if "ORA-00001" in str(e):
                        doublons += 1
                    else:
                        raise
            conn.commit()
    return inserees, doublons


def store_rejects(rejetees, run_id):
    """Enregistre les objets rejetés avec leur raison. On ne jette rien."""
    if not rejetees:
        return 0
    with oracledb.connect(**DB) as conn:
        with conn.cursor() as cur:
            for item, raison in rejetees:
                sid = item.get("station_id") if isinstance(item, dict) else None
                cur.execute(
                    "INSERT INTO velib_station_status_rejects "
                    "(source, endpoint, external_id, run_id, reason, raw_payload) "
                    "VALUES (:1, :2, :3, :4, :5, :6)",
                    [SOURCE, URL, None if sid is None else str(sid), run_id,
                     raison, json.dumps(item, sort_keys=True)],
                )
        conn.commit()
    return len(rejetees)


if __name__ == "__main__":
    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"
    valides, rejetees = split(fetch())
    inserees, doublons = store(valides, run_id)
    nb_rejets = store_rejects(rejetees, run_id)
    print(f"run {run_id} : {inserees} insérées, {doublons} doublons, {nb_rejets} rejetées")
    if rejetees:
        print("première raison :", rejetees[0][1])