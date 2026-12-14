# TP 1 – Une table dans staging, alimentée par une API

**Auteur :** Aimene HAMMANI
**Module :** M1 · Collecte & ingestion de données

## 1. API choisie

- **API :** CoinGecko, marchés (sans clé)
- **URL appelée :** `https://api.coingecko.com/api/v3/coins/markets?vs_currency=eur`
- **Où est la liste :** à la **racine** de la réponse JSON (pas de clé englobante). C'est une liste de 100 objets (valeur par défaut de l'API, sans `per_page`).
- **Champ identifiant d'un objet :** `id` (ex. `"bitcoin"`). Vérifié sur les 100 objets : aucun `id` vide, 100 `id` distincts.

Extrait d'un objet (tronqué) :

```json
{"id":"bitcoin","symbol":"btc","name":"Bitcoin","current_price":43626,"market_cap":877953410129,"market_cap_rank":1,"last_updated":"2026-12-14T15:12:46.000Z"}
```

## 2. Commandes

**Appliquer le squelette** (depuis la connexion SQL Developer `oracle-free-staging`) : ouvrir `sql/001_init_staging.sql` puis exécuter avec **F5**.
Vérification :

```sql
SELECT table_name FROM user_tables;
```

**Lancer le script d'ingestion** (identifiants lus dans le fichier `.env`, non versionné) :

```bash
python ingest_coingecko_markets.py
```

## 3. Frontières du schéma (partie 2.3)

| Connexion | Requête | Résultat obtenu |
|---|---|---|
| `oracle-free-staging` | `SELECT count(*) FROM coingecko_markets_raw;` | 400 |
| `oracle-free-admin` | `SELECT count(*) FROM staging.coingecko_markets_raw;` | 400 |
| `oracle-free-integration` | `SELECT count(*) FROM staging.coingecko_markets_raw;` | `ORA-00942: table or view "STAGING"."COINGECKO_MARKETS_RAW" does not exist` |

Remarque : le sujet attend `0` pour les deux premières lignes, mais la table contenait déjà des données au moment du test (les lancements de la partie 3 avaient eu lieu). Le résultat n'est donc pas `0` mais le nombre de lignes présentes. Ce qui est démontré : la table est visible depuis son propriétaire (`staging`) et depuis l'administrateur, et invisible depuis `integration` (Oracle répond « n'existe pas » pour ne pas révéler l'existence d'un objet à un utilisateur non autorisé).

## 4. Lancements successifs (partie 3.1)

### Lancements espacés de quelques minutes

| Run | Heure (UTC) | Résultat |
|---|---|---|
| `20261214T185236-f52846e3` | 18:52 | 100 insérées, 0 doublons |
| `20261214T185635-23bb94f7` | 18:56:35 | 100 lignes insérées |
| `20261214T185645-de410293` | 18:56:45 | 100 lignes insérées |

Les runs 2 et 3 n'ont pas produit de doublons : CoinGecko avait **réellement mis à jour ses données** entre chaque lancement. Exemple sur `bitcoin` :

| Run | `payload_hash` (début) | `last_updated` | `current_price` |
|---|---|---|---|
| `…185236…` | `5b347cce…` | 2026-12-14T18:52:52Z | 43468 |
| `…185635…` | `66ae87a7…` | 2026-12-14T18:55:52Z | 43487 |
| `…185645…` | `e18adeae…` | 2026-12-14T18:56:56Z | 43488 |

Les hash sont différents car le contenu de l'objet a changé : « même objet, contenu différent » entre comme nouvelle ligne. C'est le comportement voulu, le staging accumule. CoinGecko rafraîchit son endpoint `markets` en bloc environ toutes les minutes, donc les 100 objets changent en même temps. Les contraintes ont été vérifiées : `UQ_COINGECKO_MARKETS_RAW` (type `U`) et la clé primaire existent bien.

### Lancements enchaînés (preuve de l'absence de doublon)

```text
$ python ingest_coingecko_markets.py && python ingest_coingecko_markets.py
run 20261214T190330-ab2b4357 : 100 insérées, 0 doublons
run 20261214T190332-a045d65e : 0 insérées, 100 doublons
```

Le second lancement, 2 secondes après le premier, est tombé dans la même fenêtre de mise à jour de CoinGecko : les 100 objets sont identiques, la contrainte `UNIQUE (source, external_id, payload_hash)` lève `ORA-00001`, le script compte 100 doublons et continue.

### Requête de synthèse

```sql
SELECT run_id, count(*) AS lignes, min(ingested_at) AS debut
FROM coingecko_markets_raw
GROUP BY run_id
ORDER BY debut;
```

Résultat :

```text
20261214T185236-f52846e3   100   14-DEC-26 18.52.37.407216000 GMT
20261214T185635-23bb94f7   100   14-DEC-26 18.56.36.321259000 GMT
20261214T185645-de410293   100   14-DEC-26 18.56.46.636112000 GMT
20261214T190330-ab2b4357   100   14-DEC-26 19.31.23.724772000 GMT
```

Le run `20261214T190332-a045d65e` n'apparaît pas : il n'a inséré aucune ligne (100 doublons), donc rien à regrouper. Total en base : 400 lignes.

### Le JSON brut reste interrogeable

```sql
SELECT external_id,
       json_value(payload, '$.current_price') AS valeur,
       ingested_at
FROM coingecko_markets_raw
WHERE run_id = '20261214T185236-f52846e3'
FETCH FIRST 10 ROWS ONLY;
```

Résultat : **À COMPLÉTER** (coller les 10 lignes obtenues).

## 5. Casser quelque chose (partie 3.2)

J'ai remplacé temporairement l'URL par `https://api.coingecko.com/api/v3/coins/marketz`.

- **Le script a-t-il planté ?** Oui. `fetch()` a levé, via `raise_for_status()` :
  `requests.exceptions.HTTPError: 404 Client Error: Not Found for url: https://api.coingecko.com/api/v3/coins/marketz?vs_currency=eur`
- **Qu'y a-t-il dans la base pour ce `run_id` ?** Rien. Le script plante dans `fetch()`, avant que `store()` ne soit appelé : aucun INSERT, aucune demi-écriture. Le `run_id` n'existe qu'en mémoire et n'atteint jamais la base. Le `count(*)` est resté à **400**, avant comme après la panne.
- **Que ferais-je demain matin en voyant l'erreur ?**
  1. Lire le message : 404 = URL fausse ou API déplacée, 429 = trop d'appels, `ConnectionError` = problème réseau.
  2. Tester l'URL dans le navigateur.
  3. Vérifier la documentation et la page de statut de l'API.
  4. Corriger puis relancer. Le rejeu est sans risque grâce à la contrainte `UNIQUE`, et il n'y a pas de données partielles à nettoyer puisque `store()` ne fait qu'un seul `commit()` à la fin.
- **Après remise de l'URL correcte :** relance du script, résultat : 500 (sortie du script et `count(*)`).

## 6. Choix de conception

- Le squelette est créé par `sql/001_init_staging.sql` ; le Python ne contient **aucun** `CREATE TABLE`. Si la table manque, le script plante.
- `fetch()` ne connaît pas la base, `store()` ne connaît pas l'API.
- Une ligne par objet, avec `external_id = str(item["id"])` et un hash SHA-256 calculé sur chaque objet (`json.dumps(item, sort_keys=True)`).
- Les doublons sont attrapés (`ORA-00001`), pas évités.
- Un seul curseur et un seul `commit()` à la fin de `store()` : soit tout est écrit, soit rien.
- Les identifiants de connexion sont lus dans `.env`, listé dans `.gitignore` et absent de l'historique Git.

## 7. Organisation des dépôts

Le SQL (`sql/001_init_staging.sql`) et le script Python ont été travaillés dans deux dépôts séparés.
