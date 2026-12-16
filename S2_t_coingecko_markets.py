[1mdiff --git a/ingest_coingecko_markets.py b/ingest_coingecko_markets.py[m
[1mindex a8f0504..ede5e6d 100644[m
[1m--- a/ingest_coingecko_markets.py[m
[1m+++ b/ingest_coingecko_markets.py[m
[36m@@ -21,26 +21,32 @@[m [mdef fetch():[m
     resp.raise_for_status() # 4xx / 5xx -> exception : on ne stocke pas une erreur[m
     return resp.json()[m
 [m
[31m-def store(payload, run_id):[m
[31m-    """Insère le payload tel quel dans staging.meteo_raw. Ne crée aucune table."""[m
[31m-    raw = json.dumps(payload, sort_keys=True)[m
[31m-    payload_hash = hashlib.sha256(raw.encode()).hexdigest()[m
[32m+[m[32mdef store(items, run_id):[m
[32m+[m[32m    """Insère chaque objet de la liste dans coingecko_markets_raw. Ne crée aucune table."""[m
[32m+[m[32m    inserees, doublons = 0, 0[m
     with oracledb.connect(**DB) as conn:[m
[31m-        with conn.cursor() as cur: # en synchrone, on exécute via un curseur[m
[31m-            try:[m
[31m-                cur.execute([m
[31m-                    "INSERT INTO meteo_raw (source, endpoint, run_id, payload, payload_hash) "[m
[31m-                    "VALUES (:1, :2, :3, :4, :5)",[m
[31m-                    [SOURCE, URL, run_id, raw, payload_hash],[m
[31m-                )[m
[31m-                conn.commit()[m
[31m-                return 1[m
[31m-            except oracledb.IntegrityError as e:[m
[31m-                if "ORA-00001" in str(e): # doublon : déjà en base, on ne fait rien[m
[31m-                    return 0[m
[31m-                raise[m
[32m+[m[32m        with conn.cursor() as cur:[m
[32m+[m[32m            for item in items:[m
[32m+[m[32m                external_id = str(item["id"])[m
[32m+[m[32m                raw = json.dumps(item, sort_keys=True)[m
[32m+[m[32m                payload_hash = hashlib.sha256(raw.encode()).hexdigest()[m
[32m+[m[32m                try:[m
[32m+[m[32m                    cur.execute([m
[32m+[m[32m                        "INSERT INTO coingecko_markets_raw "[m
[32m+[m[32m                        "(source, endpoint, external_id, run_id, payload, payload_hash) "[m
[32m+[m[32m                        "VALUES (:1, :2, :3, :4, :5, :6)",[m
[32m+[m[32m                        [SOURCE, URL, external_id, run_id, raw, payload_hash],[m
[32m+[m[32m                    )[m
[32m+[m[32m                    inserees += 1[m
[32m+[m[32m                except oracledb.IntegrityError as e:[m
[32m+[m[32m                    if "ORA-00001" in str(e):[m
[32m+[m[32m                        doublons += 1[m
[32m+[m[32m                    else:[m
[32m+[m[32m                        raise[m
[32m+[m[32m            conn.commit()[m
[32m+[m[32m    return inserees, doublons[m
 [m
 if __name__ == "__main__":[m
[31m- run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"[m
[31m- n = store(fetch(), run_id)[m
[31m- print(f"run {run_id} : {n} ligne insérée")[m
[32m+[m[32m    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"[m
[32m+[m[32m    inserees, doublons = store(fetch(), run_id)[m
[32m+[m[32m    print(f"run {run_id} : {inserees} insérées, {doublons} doublons")[m
