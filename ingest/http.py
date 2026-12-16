"""Appels HTTP robustes : retry, backoff exponentiel, jitter, Retry-After."""
import logging
import random
import time

import requests

log = logging.getLogger(__name__)

# Seuls ces codes sont transitoires : on réessaie. Les autres 4xx sont définitifs.
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 5
BASE_DELAY = 1.0   # délai de départ en secondes
MAX_DELAY = 60.0   # plafond du délai


def _delay(attempt, retry_after=None):
    """Calcule l'attente avant la prochaine tentative (attempt commence à 1)."""
    # Le serveur dicte l'attente s'il envoie Retry-After (en secondes)
    if retry_after is not None:
        try:
            return min(float(retry_after), MAX_DELAY)
        except ValueError:
            pass  # Retry-After au format date : on retombe sur le backoff
    # Délai qui double à chaque tentative, plafonné, avec jitter aléatoire
    base = min(BASE_DELAY * 2 ** (attempt - 1), MAX_DELAY)
    return base * random.uniform(0.5, 1.0)


def get_with_retry(url, params=None, headers=None, timeout=10):
    """GET avec retry sur erreurs réseau, 429 et 5xx. Les autres erreurs lèvent."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        retry_after = None
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            # Erreur réseau : transitoire, on réessaie
            error = f"erreur réseau : {exc}"
        else:
            if resp.status_code < 400:
                return resp
            if resp.status_code not in RETRY_STATUS:
                # 401, 404... : définitif, on s'arrête avec le message de l'API
                raise RuntimeError(
                    f"HTTP {resp.status_code} pour {resp.url} : {resp.text[:200]}"
                )
            error = f"HTTP {resp.status_code}"
            retry_after = resp.headers.get("Retry-After")

        # Dernière tentative épuisée : on abandonne explicitement
        if attempt == MAX_ATTEMPTS:
            raise RuntimeError(f"Abandon après {MAX_ATTEMPTS} tentatives : {error}")

        wait = _delay(attempt, retry_after)
        log.warning("%s (tentative %d/%d), nouvelle tentative dans %.1fs",
                    error, attempt, MAX_ATTEMPTS, wait)
        time.sleep(wait)