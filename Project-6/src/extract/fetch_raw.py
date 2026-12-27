"""Download raw OpenLigaDB data (matches and official tables) into data/raw/."""
import json
import logging
import time
from pathlib import Path

import requests

BASE_URL = "https://api.openligadb.de"
RAW_DIR = Path("data/raw")
LEAGUES = ["bl1", "bl2"]
SEASONS = range(2010, 2026)
MAX_RETRIES = 3
EXPECTED_MATCHES = 306

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("extract")


def get_data(path):
    """Call one endpoint with up to 3 retries; return the JSON, or None on failure."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(f"{BASE_URL}/{path}", timeout=30)
            response.raise_for_status()
            return response.json()
        except (requests.exceptions.RequestException, ValueError) as error:
            log.warning("Attempt %d/%d failed for %s: %s", attempt, MAX_RETRIES, path, error)
            time.sleep(2 * attempt)
        finally:
            time.sleep(1)  # be polite to a volunteer-run API
    log.error("Giving up on %s", path)
    return None


def fetch_file(endpoint, league, season, filename):
    """Download one endpoint to data/raw/<filename> unless it is already cached."""
    target = RAW_DIR / filename
    if target.exists():
        return target
    payload = get_data(f"{endpoint}/{league}/{season}")
    if payload:
        target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        log.info("Saved %s", filename)
        return target
    return None


def completeness_report():
    """Print one line per league-season: matches, finished matches, complete or not."""
    rows = []
    for league in LEAGUES:
        for season in SEASONS:
            path = RAW_DIR / f"{league}_{season}.json"
            if not path.exists():
                rows.append((league, season, None, None, "MISSING FILE"))
                continue
            matches = json.loads(path.read_text(encoding="utf-8"))
            finished = sum(1 for m in matches if m.get("matchIsFinished"))
            ok = len(matches) == EXPECTED_MATCHES and finished == len(matches)
            rows.append((league, season, len(matches), finished, "complete" if ok else "INCOMPLETE"))
    print(f"{'league':<7}{'season':<8}{'matches':<9}{'finished':<10}status")
    for r in rows:
        print(f"{r[0]:<7}{r[1]:<8}{str(r[2]):<9}{str(r[3]):<10}{r[4]}")


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for league in LEAGUES:
        for season in SEASONS:
            fetch_file("getmatchdata", league, season, f"{league}_{season}.json")
            fetch_file("getbltable", league, season, f"table_{league}_{season}.json")
    completeness_report()


if __name__ == "__main__":
    main()