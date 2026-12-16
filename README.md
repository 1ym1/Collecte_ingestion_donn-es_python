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

---

# TP 2 – Connecteurs robustes

**À COMPLÉTER** (partie 1 uniquement : séparation fetch/store/checkpoint, pagination, retry, reprise après panne, tests).

---

# TP 3 – Du staging au mart

## 1. Source, clé métier, question

- **Source :** Vélib' Métropole, `https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole/station_status.json` (sans clé).
- **Où est la liste :** `data.stations` (la racine contient aussi `lastUpdatedOther` et `ttl`). 1 525 stations, non paginé.
- **Champ identifiant :** `station_id` (entier, 1 525 valeurs distinctes, aucune manquante).
- **Clé métier :** `station_id`. Si la même station arrive deux fois, c'est la même station : `integration` n'en garde qu'une ligne, la plus récente.
- **Question :** *« Combien de stations Vélib' opérationnelles dans chaque tranche de taux de remplissage ? »*
  - Taux de remplissage = vélos / (vélos + bornes libres).
  - Stations comptées : `is_installed`, `is_renting` et `is_returning` à 1, et vélos + bornes > 0.
  - Six tranches, sans trou ni chevauchement : `1_vide` (0 %), `2_faible` (jusqu'à 25 %), `3_moyen_bas` (jusqu'à 50 %), `4_moyen_haut` (jusqu'à 75 %), `5_eleve` (moins de 100 %), `6_plein` (100 %).

## 2. Ordre d'exécution

| Ordre | Fichier | Connexion SQL Developer |
|---|---|---|
| 1 | `sql000_create_schemas.sql` | `oracle-free-admin` |
| 2 | `sql006_init_staging_velib.sql` (table de staging) | `oracle-free-staging` |
| 3 | `sql007_rejects_velib.sql` (table de rejets) | `oracle-free-staging` |
| 4 | `sql008_create_integration_velib_stations.sql` | `oracle-free-integration` |
| 5 | `sql009_grant_staging_to_integration.sql` | `oracle-free-staging` (le propriétaire donne le droit) |
| 6 | `sql010_create_mart_velib_remplissage.sql` | `oracle-free-mart` |
| 7 | `sql011_grant_integration_to_mart.sql` | `oracle-free-integration` (le propriétaire donne le droit) |

Puis les scripts Python, depuis le dossier qui contient le `.env` (variables `DB_*`, `INTEGRATION_*` et `MART_*`, non versionnées) :

```bash
# Ingestion + validation : staging (valides) et table de rejets (invalides)
python S3_ingest_velib_station_status.py
# Démonstration des rejets avec de fausses données (à lancer UNE fois)
python S4_demo_rejets_velib.py
# staging -> integration
python S5_transform_integration_velib.py
# integration -> mart
python S6_transform_mart_velib.py
```

## 3. Tâche 1 – Vérifier

Table de staging `velib_station_status_raw` (même structure qu'au TP 1, contrainte `UNIQUE (source, external_id, payload_hash)`) et table de rejets `velib_station_status_rejects` : source, endpoint, `external_id` (peut être vide), `run_id`, `reason`, et l'objet reçu en texte (`CLOB`, car un objet rejeté peut être malformé).

| Règle | Famille | Contrôle |
|---|---|---|
| R0 | Forme | l'objet est un dictionnaire JSON |
| R1 | Champ obligatoire | `station_id` présent et non vide |
| R2 | Type | vélos, bornes et `last_reported` sont des entiers (ni texte, ni `null`, ni booléen) |
| R3 | Borne | vélos et bornes ≥ 0 ; `last_reported` > 0 et pas dans le futur (5 min de marge) |
| R4 | Liste de valeurs | `is_installed`, `is_renting`, `is_returning` valent 0 ou 1 (entiers) |

La première règle violée donne la raison du rejet. Une station avec `is_renting = 0` reste valide : c'est une valeur permise.

**Ingestion sur les vraies données :**

```text
run 20261215T114657-2f595ca7 : 1525 insérées, 0 doublons
run 20261215T114813-97b4548d : 231 insérées, 1294 doublons
run 20261215T114816-4d5b0f86 : 0 insérées, 1525 doublons
```

Le deuxième lancement a vu 231 stations changer (vélos, bornes ou `last_reported`) ; le troisième, 3 secondes plus tard, est tombé dans la même fenêtre de mise à jour de Vélib'. Total en base après ces trois lancements : 1 756 lignes (1 525 + 231), aucun `external_id` vide. Les lancements suivants affichent `0 rejetées` : les vraies données passent les règles.

**Démonstration avec de fausses données** (rien n'entre dans le staging, seuls les rejets sont écrits) :

```text
1 valide(s), 7 rejetée(s)
 - R1 station_id manquant ou vide
 - R1 station_id manquant ou vide
 - R2 num_bikes_available n'est pas un entier : 'beaucoup'
 - R2 num_docks_available n'est pas un entier : None
 - R3 num_bikes_available négatif : -3
 - R3 last_reported hors bornes : 4102444800
 - R4 is_renting doit valoir 0 ou 1 : 2
7 lignes écrites dans la table de rejets
```

```sql
-- Motifs de rejet de la démonstration
SELECT reason, count(*) FROM velib_station_status_rejects
WHERE run_id = 'demo-rejets' GROUP BY reason;
```

```text
R1 station_id manquant ou vide                          2
R2 num_bikes_available n'est pas un entier : 'beaucoup' 1
R2 num_docks_available n'est pas un entier : None       1
R3 num_bikes_available négatif : -3                     1
R3 last_reported hors bornes : 4102444800               1
R4 is_renting doit valoir 0 ou 1 : 2                    1
```

**Limite :** une station qui reste invalide est rejetée à chaque lancement, donc la table de rejets grossit. Relancer la démonstration ajoute aussi 7 lignes à chaque fois.

## 4. Tâche 2 – Ranger

Table `integration.velib_stations` : une ligne par station, colonnes typées (`station_id`, `num_bikes_available`, `num_docks_available`, `is_installed`, `is_renting`, `is_returning`, `last_reported` en entier Unix, `last_reported_at` en date UTC, `updated_at`), contrainte `UNIQUE (station_id)`. Le champ imbriqué `num_bikes_available_types` n'est pas repris : la question n'en a pas besoin.

Le droit de lecture sur la table de staging est donné à `integration` par `staging` (`sql009`).

**Transformation (`MERGE`) :** pour chaque `station_id`, on garde la version la plus récente (tri par `last_reported`, puis `ingested_at`, puis `id` pour départager), on insère les stations absentes et on ne met à jour que celles dont une valeur a changé. Le second lancement ne touche donc à rien.

```text
$ python S5_transform_integration_velib.py
integration : 1525 insérées, 0 mises à jour, 1525 stations au total
$ python S5_transform_integration_velib.py
integration : 0 insérées, 0 mises à jour, 1525 stations au total
```

**Recoupement :** 1 525 lignes dans `integration` et 1 525 `external_id` distincts dans le staging. Aucune clé en double. Extrait :

```text
43165673  1 51 1 1 1  1797334381  15-DEC-26 11.33.01 GMT
43195240  11 14 1 1 1 1797334127  15-DEC-26 11.28.47 GMT
```

## 5. Tâche 3 – Répondre

Table `mart.velib_remplissage_tranches` : une ligne par tranche (`tranche` avec `UNIQUE`, `nb_stations`, `part_pct`), plus `nb_stations_total`, le nombre de stations sur lequel la réponse est calculée (identique sur les six lignes), et `updated_at`. Le droit de lecture sur `integration.velib_stations` est donné à `mart` par `integration` (`sql011`).

**Transformation (`MERGE`) :** on part de la liste fixe des six tranches, pour qu'une tranche vide garde sa ligne avec un compte de 0, puis on y rattache les comptages. Même logique d'idempotence qu'à la tâche 2.

```text
$ python S6_transform_mart_velib.py
mart : 6 insérées, 0 mises à jour, 6 lignes au total
$ python S6_transform_mart_velib.py
mart : 0 insérées, 0 mises à jour, 6 lignes au total
```

**Résultat (1 503 stations opérationnelles sur 1 525) :**

| Tranche | Stations | Part |
|---|---|---|
| `1_vide` | 120 | 8,0 % |
| `2_faible` | 595 | 39,6 % |
| `3_moyen_bas` | 246 | 16,4 % |
| `4_moyen_haut` | 181 | 12,0 % |
| `5_eleve` | 289 | 19,2 % |
| `6_plein` | 72 | 4,8 % |

**Frontières de droits** (depuis `oracle-free-mart`) :

```text
SELECT count(*) FROM integration.velib_stations;           -> 1525
SELECT count(*) FROM staging.velib_station_status_raw;     -> ORA-00942: table or view "STAGING"."VELIB_STATION_STATUS_RAW" does not exist
```

`mart` lit `integration` mais pas le staging.

**Les lignes rejetées n'apparaissent pas dans le résultat :** les rejets n'entrent jamais en staging, donc ni dans `integration`, ni dans `mart`. Trois contrôles :

```text
-- 1. mart cohérent : somme des tranches / total annoncé / somme des parts
1503   1503   100
-- 2. run_id de la démo : dans le staging / dans la table de rejets
0   7
-- 3. integration : valeurs négatives / hors liste / dates invalides
0   0   0
```

Le contrôle porte sur le `run_id` et sur les valeurs, pas sur `station_id` : les fausses stations de la démo reprennent l'identifiant d'une vraie station, qui est légitime dans le staging.

