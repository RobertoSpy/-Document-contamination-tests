"""Folder locations and small file helpers."""
import csv
import datetime
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA, RUNS, RESULTS, PROMPTS = ROOT / "data", ROOT / "runs", ROOT / "results", ROOT / "prompts"
CONFIG = ROOT / "config.json"
ENV_FILE = ROOT / ".env"  # secrets, ignored by git

# WP-A's folder is needed only for build, rules and the tests, not for running models.
BATCH = "20261130_122412_762294"
WPA = ROOT.parent / f"WP-A-shared-{BATCH}"
WPA_INPUTS = WPA / "data" / "inputs_compact" / BATCH
WPA_RAW = WPA / "data" / "raw" / BATCH
WPA_SCHEMA = WPA / "prompts" / "pilot-0.1" / "extraction_schema.json"


class StopRun(Exception):
    """A problem the user has to solve. main.py shows the message without a traceback."""


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    """Write through a temporary file, so an interruption never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    temporary.replace(path)


def read_json(path):
    return json.loads(read(path))


def write_json(path, value):
    write(path, json.dumps(value, indent=1, ensure_ascii=False))


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def secret(name):
    """A secret from the environment, or else from a NAME=value line in .env."""
    if os.environ.get(name):
        return os.environ[name]
    lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines() if ENV_FILE.exists() else []
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip("\"'")
    return ""


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
