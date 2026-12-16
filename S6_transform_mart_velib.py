"""Transformation integration -> mart : répartition des stations Vélib'
par tranche de taux de remplissage.

Relançable : sans changement dans integration, le second lancement
n'insère ni ne modifie aucune ligne.
"""
import os

import oracledb
from dotenv import load_dotenv

# Charge le fichier .env (identifiants, jamais écrits en dur dans le code)
load_dotenv()

# Connexion en tant que mart (variables à ajouter dans .env)
DB = dict(
    user=os.environ["MART_USER"],
    password=os.environ["MART_PASSWORD"],
    dsn=os.environ["DB_DSN"],
)

MERGE_SQL = """
MERGE INTO velib_remplissage_tranches t
USING (
    WITH tranches AS (
        -- Liste fixe des 6 tranches : garantit 6 lignes même si l'une est vide
        SELECT '1_vide' AS tranche FROM dual UNION ALL
        SELECT '2_faible'       FROM dual UNION ALL
        SELECT '3_moyen_bas'    FROM dual UNION ALL
        SELECT '4_moyen_haut'   FROM dual UNION ALL
        SELECT '5_eleve'        FROM dual UNION ALL
        SELECT '6_plein'        FROM dual
    ),
    classees AS (
        -- Chaque station opérationnelle (capacité > 0) classée dans sa tranche.
        -- L'ordre des WHEN compte : vide et plein sont testés avant les pourcentages.
        SELECT CASE
                 WHEN num_bikes_available = 0 THEN '1_vide'
                 WHEN num_docks_available = 0 THEN '6_plein'
                 WHEN num_bikes_available <= 0.25 * (num_bikes_available + num_docks_available) THEN '2_faible'
                 WHEN num_bikes_available <= 0.50 * (num_bikes_available + num_docks_available) THEN '3_moyen_bas'
                 WHEN num_bikes_available <= 0.75 * (num_bikes_available + num_docks_available) THEN '4_moyen_haut'
                 ELSE '5_eleve'
               END AS tranche
        FROM integration.velib_stations
        WHERE is_installed = 1 AND is_renting = 1 AND is_returning = 1
          AND num_bikes_available + num_docks_available > 0
    ),
    comptes AS (
        -- Nombre de stations par tranche (les tranches vides sont absentes ici)
        SELECT tranche, count(*) AS nb FROM classees GROUP BY tranche
    ),
    ensemble AS (
        -- Nombre total de stations sur lequel la réponse est calculée
        SELECT count(*) AS nb_total FROM classees
    )
    SELECT tr.tranche,
           NVL(c.nb, 0) AS nb_stations,   -- 0 pour une tranche sans station
           -- Part en %, une décimale ; protégée contre une division par zéro
           CASE WHEN e.nb_total = 0 THEN 0
                ELSE ROUND(100 * NVL(c.nb, 0) / e.nb_total, 1)
           END AS part_pct,
           e.nb_total AS nb_stations_total
    FROM tranches tr
    LEFT JOIN comptes c ON c.tranche = tr.tranche
    CROSS JOIN ensemble e
) s
ON (t.tranche = s.tranche)
WHEN MATCHED THEN UPDATE SET
    t.nb_stations       = s.nb_stations,
    t.part_pct          = s.part_pct,
    t.nb_stations_total = s.nb_stations_total,
    t.updated_at        = SYSTIMESTAMP
-- On ne touche à la ligne que si une valeur a changé : c'est ce qui rend
-- le second lancement sans effet (idempotence)
WHERE t.nb_stations       <> s.nb_stations
   OR t.part_pct          <> s.part_pct
   OR t.nb_stations_total <> s.nb_stations_total
WHEN NOT MATCHED THEN INSERT (tranche, nb_stations, part_pct, nb_stations_total)
VALUES (s.tranche, s.nb_stations, s.part_pct, s.nb_stations_total)
"""


def transform():
    """Lance le MERGE. Renvoie (insérées, mises à jour, total en table)."""
    with oracledb.connect(**DB) as conn:
        with conn.cursor() as cur:
            # Nombre de lignes avant, pour déduire combien le MERGE en a insérées
            cur.execute("SELECT count(*) FROM velib_remplissage_tranches")
            avant = cur.fetchone()[0]
            cur.execute(MERGE_SQL)
            # rowcount = lignes insérées + lignes réellement modifiées
            touchees = cur.rowcount
            cur.execute("SELECT count(*) FROM velib_remplissage_tranches")
            apres = cur.fetchone()[0]
        # Un seul commit à la fin : soit tout est écrit, soit rien
        conn.commit()
    inserees = apres - avant
    return inserees, touchees - inserees, apres


if __name__ == "__main__":
    inserees, modifiees, total = transform()
    print(f"mart : {inserees} insérées, {modifiees} mises à jour, {total} lignes au total")