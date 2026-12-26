"""Fetch new EFOPIC feedback from Supabase into a local shared folder."""
import csv
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


def load_env_file():
    env_file = Path(__file__).with_name("supabase_sync.env")
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_env_file()
SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_SERVICE_KEY = os.environ["SUPABASE_SERVICE_KEY"]
SUPABASE_TABLE = os.environ.get("SUPABASE_TABLE", "feedback")
SYNC_FOLDER = Path(os.environ.get("SYNC_FOLDER", r"C:\CustomerFeedbackSync"))
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "60"))
PAGE_SIZE = int(os.environ.get("PAGE_SIZE", "1000"))


def atomic_write(path, writer):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as temp:
        writer(temp)
        temp_path = Path(temp.name)
    temp_path.replace(path)


def fetch_rows(last_id):
    response = requests.get(
        f"{SUPABASE_URL}/rest/v1/{SUPABASE_TABLE}",
        headers={
            "apikey": SUPABASE_SERVICE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        },
        params={
            "select": "*",
            "id": f"gt.{last_id}",
            "order": "id.asc",
            "limit": PAGE_SIZE,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def save_rows(rows):
    json_path = SYNC_FOLDER / "feedback.json"
    csv_path = SYNC_FOLDER / "feedback.csv"
    log_path = SYNC_FOLDER / "sync.log"
    state_path = SYNC_FOLDER / ".last_supabase_id"

    existing = []
    if json_path.exists():
        existing = json.loads(json_path.read_text(encoding="utf-8"))
    combined = existing + rows

    atomic_write(json_path, lambda file: json.dump(combined, file, ensure_ascii=False, indent=2))
    atomic_write(csv_path, lambda file: write_csv(file, combined))

    last_id = max(row["id"] for row in rows)
    atomic_write(state_path, lambda file: file.write(str(last_id)))
    timestamp = datetime.now(timezone.utc).isoformat()
    with log_path.open("a", encoding="utf-8") as log:
        log.write(f"{timestamp} saved {len(rows)} new feedback row(s)\n")


def write_csv(file, rows):
    writer = csv.DictWriter(
        file,
        fieldnames=["id", "created_at", "name", "category", "comments"],
        extrasaction="ignore",
    )
    writer.writeheader()
    writer.writerows(rows)


def run_once():
    state_path = SYNC_FOLDER / ".last_supabase_id"
    last_id = int(state_path.read_text(encoding="utf-8")) if state_path.exists() else 0
    rows = fetch_rows(last_id)
    if rows:
        save_rows(rows)
    return len(rows)


def main():
    SYNC_FOLDER.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            run_once()
        except Exception as error:
            timestamp = datetime.now(timezone.utc).isoformat()
            with (SYNC_FOLDER / "sync.log").open("a", encoding="utf-8") as log:
                log.write(f"{timestamp} ERROR {error}\n")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
