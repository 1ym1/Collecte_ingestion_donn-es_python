import hashlib, json, uuid, os
from datetime import datetime, timezone
import oracledb, requests
from dotenv import load_dotenv

load_dotenv()

SOURCE = "coingecko-markets"
URL = "https://api.coingecko.com/api/v3/coins/markets"
PARAMS = {"vs_currency": "eur"}

DB = dict(
    user=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    dsn=os.environ["DB_DSN"],
)

def fetch():
    """Appelle l'API et renvoie la réponse brute (un dict)."""
    resp = requests.get(URL, params=PARAMS, timeout=10)
    resp.raise_for_status() # 4xx / 5xx -> exception : on ne stocke pas une erreur
    return resp.json()

def store(items, run_id):
    """Insère chaque objet de la liste dans coingecko_markets_raw. Ne crée aucune table."""
    inserees, doublons = 0, 0
    with oracledb.connect(**DB) as conn:
        with conn.cursor() as cur:
            for item in items:
                external_id = str(item["id"])
                raw = json.dumps(item, sort_keys=True)
                payload_hash = hashlib.sha256(raw.encode()).hexdigest()
                try:
                    cur.execute(
                        "INSERT INTO coingecko_markets_raw "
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

if __name__ == "__main__":
    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"
    inserees, doublons = store(fetch(), run_id)
    print(f"run {run_id} : {inserees} insérées, {doublons} doublons")
