"""SQLite persistence layer for EasyDrive (`data/easydrive.db`)."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sqlite3
from pathlib import Path
import sqlite3
from typing import Any, Dict, Generator, List, Optional

from app.auth import hash_password

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "easydrive.db"
DEFAULT_STORE_PATH = DEFAULT_DB_PATH
SAMPLE_DATA_DIR = Path(__file__).resolve().parent.parent / "docs" / "sample-data"

DEMO_PASSWORDS: Dict[str, str] = {
    "admin@easydrive.ch": "admin123",
    "lukas.meier@example.ch": "owner123",
    "elena.rossi@example.ch": "owner123",
    "anna.keller@example.ch": "renter123",
    "marc.weber@example.ch": "renter123",
}

DEFAULT_SEED_CREATED_AT = "2026-11-01T08:00:00Z"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_connection(db_path: Path = DEFAULT_DB_PATH) -> Generator[sqlite3.Connection, None, None]:
    """Open a SQLite connection with foreign-key enforcement and dict-like rows."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Safely add a missing column to an existing SQLite table."""
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _create_schema(conn: sqlite3.Connection) -> None:
    """Create EasyDrive relational tables and indexes if they do not exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL CHECK(role IN ('renter', 'owner', 'admin')),
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vehicles (
            vehicle_id INTEGER PRIMARY KEY,
            owner_id INTEGER NOT NULL,
            make TEXT NOT NULL,
            model TEXT NOT NULL,
            year INTEGER NOT NULL,
            license_plate TEXT NOT NULL,
            location TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Compact',
            transmission TEXT NOT NULL DEFAULT 'automatic',
            fuel_type TEXT NOT NULL DEFAULT 'electric',
            seats INTEGER NOT NULL DEFAULT 5,
            daily_rate_chf REAL NOT NULL CHECK(daily_rate_chf > 0),
            is_active INTEGER NOT NULL DEFAULT 1,
            rating REAL NOT NULL DEFAULT 5.0,
            image_url TEXT,
            description TEXT,
            FOREIGN KEY (owner_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS bookings (
            booking_id INTEGER PRIMARY KEY,
            vehicle_id INTEGER NOT NULL,
            renter_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            rental_days INTEGER NOT NULL,
            total_price_chf REAL NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('PENDING', 'CONFIRMED', 'CANCELLED', 'COMPLETED')),
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            FOREIGN KEY (renter_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_vehicles_location ON vehicles(location);
        CREATE INDEX IF NOT EXISTS idx_vehicles_owner ON vehicles(owner_id);
        CREATE INDEX IF NOT EXISTS idx_bookings_vehicle ON bookings(vehicle_id);
        CREATE INDEX IF NOT EXISTS idx_bookings_renter ON bookings(renter_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        """
    )
    # Forward-compatible column checks for pre-existing SQLite files
    _ensure_column(conn, "users", "password_hash", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "users", "is_active", "INTEGER NOT NULL DEFAULT 1")
    _ensure_column(conn, "users", "created_at", f"TEXT NOT NULL DEFAULT '{DEFAULT_SEED_CREATED_AT}'")
    _ensure_column(conn, "vehicles", "category", "TEXT NOT NULL DEFAULT 'Compact'")
    _ensure_column(conn, "vehicles", "rating", "REAL NOT NULL DEFAULT 5.0")
    _ensure_column(conn, "vehicles", "image_url", "TEXT")
    _ensure_column(conn, "vehicles", "description", "TEXT")


def _row_to_user(row: sqlite3.Row, include_hash: bool = False) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "user_id": int(row["user_id"]),
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }
    if include_hash:
        data["password_hash"] = row["password_hash"]
    return data


def _row_to_vehicle(row: sqlite3.Row) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "vehicle_id": int(row["vehicle_id"]),
        "owner_id": int(row["owner_id"]),
        "make": row["make"],
        "model": row["model"],
        "year": int(row["year"]),
        "license_plate": row["license_plate"],
        "location": row["location"],
        "category": row["category"] or "Compact",
        "transmission": row["transmission"],
        "fuel_type": row["fuel_type"],
        "seats": int(row["seats"]),
        "daily_rate_chf": float(row["daily_rate_chf"]),
        "is_active": bool(row["is_active"]),
        "rating": float(row["rating"]) if "rating" in row.keys() and row["rating"] is not None else 5.0,
        "image_url": row["image_url"],
        "description": row["description"],
    }
    if "owner_name" in row.keys():
        data["owner_name"] = row["owner_name"]
    if "active_bookings_count" in row.keys():
        data["active_bookings_count"] = int(row["active_bookings_count"])
    return data


def _row_to_booking(row: sqlite3.Row) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "booking_id": int(row["booking_id"]),
        "vehicle_id": int(row["vehicle_id"]),
        "renter_id": int(row["renter_id"]),
        "start_date": row["start_date"],
        "end_date": row["end_date"],
        "rental_days": int(row["rental_days"]),
        "total_price_chf": float(row["total_price_chf"]),
        "status": row["status"],
        "notes": row["notes"],
        "created_at": row["created_at"],
    }
    if "vehicle_name" in row.keys():
        data["vehicle_name"] = row["vehicle_name"]
    if "vehicle_location" in row.keys():
        data["vehicle_location"] = row["vehicle_location"]
    if "owner_id" in row.keys():
        data["owner_id"] = int(row["owner_id"]) if row["owner_id"] is not None else None
    if "owner_name" in row.keys():
        data["owner_name"] = row["owner_name"]
    if "renter_name" in row.keys():
        data["renter_name"] = row["renter_name"]
    if "renter_email" in row.keys():
        data["renter_email"] = row["renter_email"]
    return data


def _seed_into_connection(conn: sqlite3.Connection) -> None:
    """Populate users, vehicles, and bookings from `docs/sample-data/`."""
    with (SAMPLE_DATA_DIR / "users.json").open("r", encoding="utf-8") as u_file:
        users = json.load(u_file)
    with (SAMPLE_DATA_DIR / "vehicles.json").open("r", encoding="utf-8") as v_file:
        vehicles = json.load(v_file)
    with (SAMPLE_DATA_DIR / "bookings.json").open("r", encoding="utf-8") as b_file:
        bookings = json.load(b_file)

    # Ensure seeded admin account is always present
    if not any(u.get("email", "").lower() == "admin@easydrive.ch" for u in users):
        users.insert(
            0,
            {
                "user_id": 1,
                "name": "Admin User",
                "email": "admin@easydrive.ch",
                "role": "admin",
                "is_active": True,
            },
        )

    for user in users:
        email = user["email"].strip().lower()
        raw_password = DEMO_PASSWORDS.get(email, "demo1234")
        conn.execute(
            """
            INSERT INTO users (user_id, name, email, role, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user["user_id"]),
                user["name"],
                email,
                user["role"],
                hash_password(raw_password),
                1 if user.get("is_active", True) else 0,
                user.get("created_at", DEFAULT_SEED_CREATED_AT),
            ),
        )

    for vehicle in vehicles:
        conn.execute(
            """
            INSERT INTO vehicles (
                vehicle_id, owner_id, make, model, year, license_plate,
                location, category, transmission, fuel_type, seats,
                daily_rate_chf, is_active, rating, image_url, description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(vehicle["vehicle_id"]),
                int(vehicle["owner_id"]),
                vehicle["make"],
                vehicle["model"],
                int(vehicle["year"]),
                vehicle["license_plate"],
                vehicle["location"],
                vehicle.get("category", "Compact"),
                vehicle.get("transmission", "automatic"),
                vehicle.get("fuel_type", "electric"),
                int(vehicle.get("seats", 5)),
                float(vehicle["daily_rate_chf"]),
                1 if vehicle.get("is_active", True) else 0,
                float(vehicle.get("rating", 5.0)),
                vehicle.get("image_url"),
                vehicle.get("description"),
            ),
        )

    for booking in bookings:
        conn.execute(
            """
            INSERT INTO bookings (
                booking_id, vehicle_id, renter_id, start_date, end_date,
                rental_days, total_price_chf, status, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(booking["booking_id"]),
                int(booking["vehicle_id"]),
                int(booking["renter_id"]),
                booking["start_date"],
                booking["end_date"],
                int(booking["rental_days"]),
                float(booking["total_price_chf"]),
                booking["status"],
                booking.get("notes"),
                booking.get("created_at", _utc_now_iso()),
            ),
        )


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Initialize SQLite schema and seed demo data if the database is empty."""
    with get_connection(db_path) as conn:
        _create_schema(conn)
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count == 0:
            _seed_into_connection(conn)


ensure_db_initialized = init_db


def reset_store(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Reset the SQLite database (`data/easydrive.db`) to the initial demo dataset."""
    with get_connection(db_path) as conn:
        _create_schema(conn)
        conn.execute("DELETE FROM sessions")
        conn.execute("DELETE FROM bookings")
        conn.execute("DELETE FROM vehicles")
        conn.execute("DELETE FROM users")
        _seed_into_connection(conn)
    return load_store(db_path)


def load_store(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Return a full snapshot of users, vehicles, and bookings from SQLite."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        users = [
            _row_to_user(row)
            for row in conn.execute("SELECT * FROM users ORDER BY user_id ASC").fetchall()
        ]
        vehicles = [
            _row_to_vehicle(row)
            for row in conn.execute(
                """
                SELECT v.*, u.name AS owner_name
                FROM vehicles v
                LEFT JOIN users u ON u.user_id = v.owner_id
                ORDER BY v.vehicle_id ASC
                """
            ).fetchall()
        ]
        bookings = [
            _row_to_booking(row)
            for row in conn.execute(
                """
                SELECT
                    b.*,
                    (v.make || ' ' || v.model) AS vehicle_name,
                    v.location AS vehicle_location,
                    v.owner_id AS owner_id,
                    o.name AS owner_name,
                    r.name AS renter_name,
                    r.email AS renter_email
                FROM bookings b
                LEFT JOIN vehicles v ON v.vehicle_id = b.vehicle_id
                LEFT JOIN users o ON o.user_id = v.owner_id
                LEFT JOIN users r ON r.user_id = b.renter_id
                ORDER BY b.booking_id ASC
                """
            ).fetchall()
        ]
    return {"users": users, "vehicles": vehicles, "bookings": bookings}


# ---------------------------------------------------------------------------
# User & Session queries
# ---------------------------------------------------------------------------


def get_user_by_id(
    user_id: int, include_hash: bool = False, db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return _row_to_user(row, include_hash=include_hash) if row else None


def get_user_by_email(
    email: str, include_hash: bool = False, db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),)
        ).fetchone()
        return _row_to_user(row, include_hash=include_hash) if row else None


def create_user_record(
    name: str,
    email: str,
    role: str,
    password_hash: str,
    is_active: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    init_db(db_path)
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        max_id = conn.execute("SELECT COALESCE(MAX(user_id), 0) FROM users").fetchone()[0]
        next_id = max(int(max_id) + 1, 50)
        conn.execute(
            """
            INSERT INTO users (user_id, name, email, role, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (next_id, name.strip(), email.strip().lower(), role, password_hash, 1 if is_active else 0, now),
        )
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (next_id,)).fetchone()
        return _row_to_user(row)


def update_user_record(
    user_id: int,
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
    name: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    fields: List[str] = []
    params: List[Any] = []
    if role is not None:
        fields.append("role = ?")
        params.append(role)
    if is_active is not None:
        fields.append("is_active = ?")
        params.append(1 if is_active else 0)
    if name is not None:
        fields.append("name = ?")
        params.append(name.strip())

    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not existing:
            return None
        if fields:
            params.append(user_id)
            conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE user_id = ?", params)
            if is_active is False:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return _row_to_user(row)


def list_users_with_stats(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                u.*,
                (SELECT COUNT(*) FROM vehicles v WHERE v.owner_id = u.user_id) AS vehicles_count,
                (SELECT COUNT(*) FROM bookings b WHERE b.renter_id = u.user_id) AS bookings_count
            FROM users u
            ORDER BY u.user_id ASC
            """
        ).fetchall()
        results: List[Dict[str, Any]] = []
        for row in rows:
            item = _row_to_user(row)
            item["vehicles_count"] = int(row["vehicles_count"])
            item["bookings_count"] = int(row["bookings_count"])
            results.append(item)
        return results


def create_session_record(
    token: str, user_id: int, created_at: str, expires_at: str, db_path: Path = DEFAULT_DB_PATH
) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_id, created_at, expires_at),
        )


def get_user_by_session_token(
    token: str, db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT u.*, s.expires_at
            FROM sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] < now:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
        return _row_to_user(row)


def delete_session_token(token: str, db_path: Path = DEFAULT_DB_PATH) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


# ---------------------------------------------------------------------------
# Vehicle queries
# ---------------------------------------------------------------------------


def list_vehicles_rows(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                v.*,
                u.name AS owner_name,
                (
                    SELECT COUNT(*) FROM bookings b
                    WHERE b.vehicle_id = v.vehicle_id
                      AND b.status IN ('PENDING', 'CONFIRMED')
                ) AS active_bookings_count
            FROM vehicles v
            LEFT JOIN users u ON u.user_id = v.owner_id
            ORDER BY v.vehicle_id ASC
            """
        ).fetchall()
        return [_row_to_vehicle(r) for r in rows]


def get_vehicle_row(vehicle_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                v.*,
                u.name AS owner_name,
                (
                    SELECT COUNT(*) FROM bookings b
                    WHERE b.vehicle_id = v.vehicle_id
                      AND b.status IN ('PENDING', 'CONFIRMED')
                ) AS active_bookings_count
            FROM vehicles v
            LEFT JOIN users u ON u.user_id = v.owner_id
            WHERE v.vehicle_id = ?
            """,
            (vehicle_id,),
        ).fetchone()
        return _row_to_vehicle(row) if row else None


def insert_vehicle_row(data: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        max_id = conn.execute("SELECT COALESCE(MAX(vehicle_id), 100) FROM vehicles").fetchone()[0]
        next_id = int(max_id) + 1
        conn.execute(
            """
            INSERT INTO vehicles (
                vehicle_id, owner_id, make, model, year, license_plate,
                location, category, transmission, fuel_type, seats,
                daily_rate_chf, is_active, rating, image_url, description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_id,
                int(data["owner_id"]),
                data["make"].strip(),
                data["model"].strip(),
                int(data["year"]),
                data["license_plate"].strip(),
                data["location"].strip(),
                data.get("category", "Compact"),
                data.get("transmission", "automatic"),
                data.get("fuel_type", "electric"),
                int(data.get("seats", 5)),
                float(data["daily_rate_chf"]),
                1 if data.get("is_active", True) else 0,
                float(data.get("rating", 5.0)),
                data.get("image_url"),
                data.get("description"),
            ),
        )
    created = get_vehicle_row(next_id, db_path)
    assert created is not None
    return created


def update_vehicle_row(
    vehicle_id: int, updates: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    allowed = {
        "make",
        "model",
        "year",
        "license_plate",
        "location",
        "category",
        "transmission",
        "fuel_type",
        "seats",
        "daily_rate_chf",
        "is_active",
        "rating",
        "image_url",
        "description",
    }
    fields: List[str] = []
    params: List[Any] = []
    for key, value in updates.items():
        if key not in allowed:
            continue
        fields.append(f"{key} = ?")
        if key == "is_active":
            params.append(1 if value else 0)
        else:
            params.append(value)

    with get_connection(db_path) as conn:
        exists = conn.execute("SELECT 1 FROM vehicles WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
        if not exists:
            return None
        if fields:
            params.append(vehicle_id)
            conn.execute(f"UPDATE vehicles SET {', '.join(fields)} WHERE vehicle_id = ?", params)

    return get_vehicle_row(vehicle_id, db_path)


def delete_vehicle_row(vehicle_id: int, db_path: Path = DEFAULT_DB_PATH) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (vehicle_id,))
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Booking queries
# ---------------------------------------------------------------------------


def list_bookings_rows(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                b.*,
                (v.make || ' ' || v.model) AS vehicle_name,
                v.location AS vehicle_location,
                v.owner_id AS owner_id,
                o.name AS owner_name,
                r.name AS renter_name,
                r.email AS renter_email
            FROM bookings b
            LEFT JOIN vehicles v ON v.vehicle_id = b.vehicle_id
            LEFT JOIN users o ON o.user_id = v.owner_id
            LEFT JOIN users r ON r.user_id = b.renter_id
            ORDER BY b.booking_id DESC
            """
        ).fetchall()
        return [_row_to_booking(r) for r in rows]


def get_booking_row(booking_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                b.*,
                (v.make || ' ' || v.model) AS vehicle_name,
                v.location AS vehicle_location,
                v.owner_id AS owner_id,
                o.name AS owner_name,
                r.name AS renter_name,
                r.email AS renter_email
            FROM bookings b
            LEFT JOIN vehicles v ON v.vehicle_id = b.vehicle_id
            LEFT JOIN users o ON o.user_id = v.owner_id
            LEFT JOIN users r ON r.user_id = b.renter_id
            WHERE b.booking_id = ?
            """,
            (booking_id,),
        ).fetchone()
        return _row_to_booking(row) if row else None


def insert_booking_row(data: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        max_id = conn.execute("SELECT COALESCE(MAX(booking_id), 9011) FROM bookings").fetchone()[0]
        next_id = 9012 if int(max_id) < 9011 else int(max_id) + 1
        conn.execute(
            """
            INSERT INTO bookings (
                booking_id, vehicle_id, renter_id, start_date, end_date,
                rental_days, total_price_chf, status, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_id,
                int(data["vehicle_id"]),
                int(data["renter_id"]),
                data["start_date"],
                data["end_date"],
                int(data["rental_days"]),
                float(data["total_price_chf"]),
                data["status"],
                data.get("notes"),
                data["created_at"],
            ),
        )
    created = get_booking_row(next_id, db_path)
    assert created is not None
    return created


def update_booking_status_row(
    booking_id: int, new_status: str, db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE bookings SET status = ? WHERE booking_id = ?", (new_status, booking_id)
        )
        if cur.rowcount == 0:
            return None
    return get_booking_row(booking_id, db_path)
