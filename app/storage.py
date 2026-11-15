"""JSON-file storage layer for EasyDrive (`data/store.json`)."""

import json
from pathlib import Path
from typing import Any, Dict

DEFAULT_STORE_PATH = Path(__file__).resolve().parent.parent / "data" / "store.json"
SAMPLE_DATA_DIR = Path(__file__).resolve().parent.parent / "docs" / "sample-data"


def load_store(store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """Read the persistent JSON store from disk into memory."""
    if not store_path.exists():
        return reset_store(store_path)
    with store_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_store(data: Dict[str, Any], store_path: Path = DEFAULT_STORE_PATH) -> None:
    """Persist the updated store dictionary back to `data/store.json`."""
    store_path.parent.mkdir(parents=True, exist_ok=True)
    with store_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def reset_store(store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """Reset `data/store.json` from the reference sample JSON files in `docs/sample-data/`."""
    with (SAMPLE_DATA_DIR / "users.json").open("r", encoding="utf-8") as u_file:
        users = json.load(u_file)
    with (SAMPLE_DATA_DIR / "vehicles.json").open("r", encoding="utf-8") as v_file:
        vehicles = json.load(v_file)
    with (SAMPLE_DATA_DIR / "bookings.json").open("r", encoding="utf-8") as b_file:
        bookings = json.load(b_file)

    initial_state: Dict[str, Any] = {
        "users": users,
        "vehicles": vehicles,
        "bookings": bookings,
    }
    save_store(initial_state, store_path)
    return initial_state
