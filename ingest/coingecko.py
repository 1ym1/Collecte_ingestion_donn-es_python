"""Connecteur CoinGecko : pagination complète, checkpoint par page."""
import logging
import os
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv

from ingest.db import get_checkpoint, get_connection, set_checkpoint
from ingest.http import get_with_retry
from ingest.store import store

load_dotenv()
log = logging.getLogger(__name__)

SOURCE = "coingecko_markets"     # nom de l'API, écrit dans la colonne source
CONNECTOR = "coingecko_markets"  # clé de la ligne dans la table checkpoints


def fetch_page(url, per_page, page):
    """Demande une page à l'API. Renvoie (liste d'objets, réponse HTTP)."""
    params = {"vs_currency": "eur", "per_page": per_page, "page": page}
    resp = get_with_retry(url, params=params)
    return resp.json(), resp


def make_run_id():
    """Identifiant unique de l'exécution : date UTC + suffixe aléatoire."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return f"{stamp}-{uuid.uuid4().hex[:8]}"


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    url = os.environ["COINGECKO_URL"]
    per_page = int(os.environ["COINGECKO_PER_PAGE"])
    run_id = make_run_id()
    total_ins = total_dup = 0

    conn = get_connection()
    try:
        # Reprise : on repart de la page notée dans le checkpoint, sinon page 1
        checkpoint = get_checkpoint(conn, CONNECTOR)
        page = int(checkpoint) if checkpoint else 1
        log.info("run %s : départ à la page %d", run_id, page)

        while True:
            items, resp = fetch_page(url, per_page, page)
            # Arrêt dicté par l'API : une page vide = plus rien à lire
            if not items:
                break

            # 1) insérer la page, 2) commiter, 3) checkpointer la page suivante
            with conn.cursor() as cur:
                ins, dup = store(cur, items, SOURCE, resp.url, run_id)
            conn.commit()
            set_checkpoint(conn, CONNECTOR, str(page + 1))

            total_ins += ins
            total_dup += dup
            # Quota restant : seulement si l'API l'indique dans ses en-têtes
            quota = resp.headers.get("x-ratelimit-remaining", "n/a")
            log.info("page %d : %s | %d objets (%d insérées, %d doublons) | quota restant : %s",
                     page, resp.url, len(items), ins, dup, quota)
            page += 1

        # Tout est passé : le prochain run repartira de zéro
        set_checkpoint(conn, CONNECTOR, None)
    finally:
        # En cas d'erreur, la page en cours (non commitée) est annulée
        conn.close()

    print(f"run {run_id} : {total_ins} insérées, {total_dup} doublons")


if __name__ == "__main__":
    main()