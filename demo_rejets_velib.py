"""Démonstration de la tâche 1 : de fausses stations passent devant les règles.

Seuls les rejets sont écrits en base (table velib_station_status_rejects, run_id
'demo-rejets'). Rien n'entre dans le staging : la démonstration ne le pollue pas.
"""
import copy, time

from ingest_velib_station_status import split, store_rejects

# Une station valide, au format de l'API Vélib'
base = {
    "station_id": 213688169,
    "num_bikes_available": 34,
    "numBikesAvailable": 34,
    "num_bikes_available_types": [{"mechanical": 7}, {"ebike": 27}],
    "num_docks_available": 1,
    "numDocksAvailable": 1,
    "is_installed": 1,
    "is_returning": 1,
    "is_renting": 1,
    "last_reported": int(time.time()) - 60,
    "stationCode": "16107",
    "station_opening_hours": None,
}


def variante(**changes):
    s = copy.deepcopy(base)
    s.update(changes)
    return s


fausses = [
    variante(),                                              # témoin : valide
    {k: v for k, v in base.items() if k != "station_id"},    # R1 : champ absent
    variante(station_id=""),                                 # R1 : champ vide
    variante(num_bikes_available="beaucoup"),                # R2 : texte
    variante(num_docks_available=None),                      # R2 : null
    variante(num_bikes_available=-3),                        # R3 : négatif
    variante(last_reported=4102444800),                      # R3 : date en 2100
    variante(is_renting=2),                                  # R4 : hors liste
]

valides, rejetees = split(fausses)
print(f"{len(valides)} valide(s), {len(rejetees)} rejetée(s)")
for _, raison in rejetees:
    print(" -", raison)
print(store_rejects(rejetees, "demo-rejets"), "lignes écrites dans la table de rejets")