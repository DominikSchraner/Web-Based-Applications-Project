"""SQLite relational database storage layer for EasyDrive (`data/easydrive.db`)."""

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "easydrive.db"
DEFAULT_STORE_PATH = Path(__file__).resolve().parent.parent / "data" / "store.json"
SAMPLE_DATA_DIR = Path(__file__).resolve().parent.parent / "docs" / "sample-data"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('renter', 'owner', 'admin'))
);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id INTEGER PRIMARY KEY,
    owner_id INTEGER NOT NULL,
    make TEXT NOT NULL,
    model TEXT NOT NULL,
    year INTEGER NOT NULL,
    license_plate TEXT NOT NULL,
    location TEXT NOT NULL,
    transmission TEXT NOT NULL DEFAULT 'automatic',
    fuel_type TEXT NOT NULL DEFAULT 'electric',
    seats INTEGER NOT NULL DEFAULT 5,
    daily_rate_chf REAL NOT NULL CHECK (daily_rate_chf > 0),
    is_active INTEGER NOT NULL DEFAULT 1,
    category TEXT NOT NULL DEFAULT 'Compact',
    rating REAL NOT NULL DEFAULT 5.0,
    image_url TEXT,
    FOREIGN KEY (owner_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id INTEGER PRIMARY KEY,
    vehicle_id INTEGER NOT NULL,
    renter_id INTEGER NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    rental_days INTEGER NOT NULL CHECK (rental_days >= 1),
    total_price_chf REAL NOT NULL CHECK (total_price_chf >= 0),
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'CONFIRMED', 'CANCELLED', 'COMPLETED')),
    notes TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id),
    FOREIGN KEY (renter_id) REFERENCES users(user_id)
);
"""


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with row factory and foreign keys enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _vehicle_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["is_active"] = bool(d["is_active"])
    d["daily_rate_chf"] = float(d["daily_rate_chf"])
    d["rating"] = float(d.get("rating", 5.0))
    return d


def _booking_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["total_price_chf"] = float(d["total_price_chf"])
    return d


def ensure_db_initialized(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Ensure the SQLite database and tables exist; seed from sample JSON if empty."""
    if not db_path.exists():
        reset_store(db_path=db_path)
        return
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        count = conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0]
        if count == 0:
            reset_store(db_path=db_path)


def load_store(
    store_path: Path = DEFAULT_STORE_PATH, db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, List[Dict[str, Any]]]:
    """Read all users, vehicles, and bookings from the SQLite database `data/easydrive.db`."""
    ensure_db_initialized(db_path)
    with get_connection(db_path) as conn:
        users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY user_id").fetchall()]
        vehicles = [
            _vehicle_row_to_dict(r)
            for r in conn.execute("SELECT * FROM vehicles ORDER BY vehicle_id").fetchall()
        ]
        bookings = [
            _booking_row_to_dict(r)
            for r in conn.execute("SELECT * FROM bookings ORDER BY booking_id").fetchall()
        ]
    return {"users": users, "vehicles": vehicles, "bookings": bookings}


def save_store(
    data: Dict[str, Any],
    store_path: Path = DEFAULT_STORE_PATH,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Persist the provided store state into the SQLite database (`data/easydrive.db`) and JSON mirror (`data/store.json`)."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.execute("DELETE FROM bookings")
        conn.execute("DELETE FROM vehicles")
        conn.execute("DELETE FROM users")

        for u in data.get("users", []):
            conn.execute(
                "INSERT INTO users (user_id, name, email, role) VALUES (?, ?, ?, ?)",
                (u["user_id"], u["name"], u["email"], u["role"]),
            )

        for v in data.get("vehicles", []):
            conn.execute(
                """
                INSERT INTO vehicles (
                    vehicle_id, owner_id, make, model, year, license_plate,
                    location, transmission, fuel_type, seats, daily_rate_chf,
                    is_active, category, rating, image_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    v["vehicle_id"],
                    v["owner_id"],
                    v["make"],
                    v["model"],
                    v["year"],
                    v["license_plate"],
                    v["location"],
                    v.get("transmission", "automatic"),
                    v.get("fuel_type", "electric"),
                    v.get("seats", 5),
                    float(v["daily_rate_chf"]),
                    1 if v.get("is_active", True) else 0,
                    v.get("category", "Compact"),
                    float(v.get("rating", 5.0)),
                    v.get(
                        "image_url",
                        "https://images.unsplash.com/photo-1549399542-7e3f8b79c341?auto=format&fit=crop&w=800&q=80",
                    ),
                ),
            )

        for b in data.get("bookings", []):
            conn.execute(
                """
                INSERT INTO bookings (
                    booking_id, vehicle_id, renter_id, start_date, end_date,
                    rental_days, total_price_chf, status, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    b["booking_id"],
                    b["vehicle_id"],
                    b["renter_id"],
                    str(b["start_date"]),
                    str(b["end_date"]),
                    int(b["rental_days"]),
                    float(b["total_price_chf"]),
                    b["status"],
                    b.get("notes"),
                    b["created_at"],
                ),
            )
        conn.commit()

    # Also write JSON snapshot to data/store.json for easy file inspection
    store_path.parent.mkdir(parents=True, exist_ok=True)
    with store_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def reset_store(
    store_path: Path = DEFAULT_STORE_PATH, db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Reset the SQLite database (`data/easydrive.db`) and `data/store.json` from `docs/sample-data/`."""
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
    save_store(initial_state, store_path=store_path, db_path=db_path)
    return initial_state
