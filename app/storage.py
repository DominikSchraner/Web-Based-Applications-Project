"""SQLite persistence layer for EasyDrive (`data/easydrive.db`)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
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

SEED_MESSAGES: List[Dict[str, Any]] = [
    {
        "booking_id": 9001,
        "sender_id": 42,
        "content": "Hi Elena! I will arrive near Zurich HB around 09:00 for the in-person handover. Does that work for you?",
        "created_at": "2026-11-11T10:15:00Z",
    },
    {
        "booking_id": 9001,
        "sender_id": 15,
        "content": "Hi Anna! 09:00 at the parking deck works great. Please bring your physical driver's license so we can complete the check-in protocol together.",
        "created_at": "2026-11-11T10:42:00Z",
    },
    {
        "booking_id": 9005,
        "sender_id": 48,
        "content": "Hello Lukas, looking forward to picking up the VW ID.3 in Basel. Where should we meet?",
        "created_at": "2026-11-13T14:20:00Z",
    },
    {
        "booking_id": 9005,
        "sender_id": 12,
        "content": "Hi Marc! Let's meet at Basel SBB South Exit at 08:30. The car will be fully charged.",
        "created_at": "2026-11-13T15:05:00Z",
    },
]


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


def _migrate_legacy_users_table(conn: sqlite3.Connection) -> None:
    """Migrate pre-existing users table from ('renter','owner','admin') to unified ('user','admin')."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).fetchone()
    if not row or not row["sql"]:
        return
    sql_text = str(row["sql"])
    if "'renter'" not in sql_text and "'owner'" not in sql_text:
        return

    existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    has_dl_num = "drivers_license_number" in existing_cols
    has_dl_img = "drivers_license_image" in existing_cols

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute(
            """
            CREATE TABLE users_unified_tmp (
                user_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'admin')),
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                drivers_license_number TEXT,
                drivers_license_image TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        dl_num_expr = "drivers_license_number" if has_dl_num else "NULL"
        dl_img_expr = "drivers_license_image" if has_dl_img else "NULL"
        conn.execute(
            f"""
            INSERT INTO users_unified_tmp (
                user_id, name, email, role, password_hash, is_active,
                drivers_license_number, drivers_license_image, created_at
            )
            SELECT
                user_id,
                name,
                email,
                CASE WHEN role = 'admin' THEN 'admin' ELSE 'user' END,
                password_hash,
                is_active,
                {dl_num_expr},
                {dl_img_expr},
                created_at
            FROM users
            """
        )
        conn.execute("DROP TABLE users")
        conn.execute("ALTER TABLE users_unified_tmp RENAME TO users")
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _create_schema(conn: sqlite3.Connection) -> None:
    """Create EasyDrive relational tables and indexes if they do not exist."""
    _migrate_legacy_users_table(conn)

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'admin')),
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            drivers_license_number TEXT,
            drivers_license_image TEXT,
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
            drivers_license_number TEXT,
            drivers_license_image TEXT,
            payment_cardholder TEXT,
            payment_card_number TEXT,
            payment_expiry TEXT,
            payment_cvc TEXT,
            payment_status TEXT NOT NULL DEFAULT 'PAID',
            created_at TEXT NOT NULL,
            FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            FOREIGN KEY (renter_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            message_id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES bookings(booking_id) ON DELETE CASCADE,
            FOREIGN KEY (sender_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS handover_protocols (
            protocol_id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            phase TEXT NOT NULL CHECK(phase IN ('CHECK_IN', 'CHECK_OUT')),
            mileage_km INTEGER,
            condition_notes TEXT,
            license_checked_by_host INTEGER NOT NULL DEFAULT 0,
            photos_json TEXT NOT NULL DEFAULT '[]',
            renter_confirmed INTEGER NOT NULL DEFAULT 0,
            renter_confirmed_at TEXT,
            host_confirmed INTEGER NOT NULL DEFAULT 0,
            host_confirmed_at TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(booking_id, phase),
            FOREIGN KEY (booking_id) REFERENCES bookings(booking_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_vehicles_location ON vehicles(location);
        CREATE INDEX IF NOT EXISTS idx_vehicles_owner ON vehicles(owner_id);
        CREATE INDEX IF NOT EXISTS idx_bookings_vehicle ON bookings(vehicle_id);
        CREATE INDEX IF NOT EXISTS idx_bookings_renter ON bookings(renter_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_messages_booking ON messages(booking_id);
        CREATE INDEX IF NOT EXISTS idx_handover_booking ON handover_protocols(booking_id);
        """
    )

    # Forward-compatible column checks for pre-existing SQLite files
    _ensure_column(conn, "users", "password_hash", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "users", "is_active", "INTEGER NOT NULL DEFAULT 1")
    _ensure_column(conn, "users", "drivers_license_number", "TEXT")
    _ensure_column(conn, "users", "drivers_license_image", "TEXT")
    _ensure_column(conn, "users", "created_at", f"TEXT NOT NULL DEFAULT '{DEFAULT_SEED_CREATED_AT}'")

    _ensure_column(conn, "vehicles", "category", "TEXT NOT NULL DEFAULT 'Compact'")
    _ensure_column(conn, "vehicles", "rating", "REAL NOT NULL DEFAULT 5.0")
    _ensure_column(conn, "vehicles", "image_url", "TEXT")
    _ensure_column(conn, "vehicles", "description", "TEXT")

    _ensure_column(conn, "bookings", "drivers_license_number", "TEXT")
    _ensure_column(conn, "bookings", "drivers_license_image", "TEXT")
    _ensure_column(conn, "bookings", "payment_cardholder", "TEXT")
    _ensure_column(conn, "bookings", "payment_card_number", "TEXT")
    _ensure_column(conn, "bookings", "payment_expiry", "TEXT")
    _ensure_column(conn, "bookings", "payment_cvc", "TEXT")
    _ensure_column(conn, "bookings", "payment_status", "TEXT NOT NULL DEFAULT 'PAID'")


def _row_to_user(row: sqlite3.Row, include_hash: bool = False) -> Dict[str, Any]:
    dl_number = row["drivers_license_number"] if "drivers_license_number" in row.keys() else None
    dl_image = row["drivers_license_image"] if "drivers_license_image" in row.keys() else None
    raw_role = row["role"]
    normalized_role = "admin" if raw_role == "admin" else "user"
    data: Dict[str, Any] = {
        "user_id": int(row["user_id"]),
        "name": row["name"],
        "email": row["email"],
        "role": normalized_role,
        "is_active": bool(row["is_active"]),
        "drivers_license_number": dl_number,
        "drivers_license_image": dl_image,
        "has_drivers_license": bool((dl_number and str(dl_number).strip()) or (dl_image and str(dl_image).strip())),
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
    keys = row.keys()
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
        "drivers_license_number": row["drivers_license_number"] if "drivers_license_number" in keys else None,
        "drivers_license_image": row["drivers_license_image"] if "drivers_license_image" in keys else None,
        "payment_cardholder": row["payment_cardholder"] if "payment_cardholder" in keys else None,
        "payment_card_number": row["payment_card_number"] if "payment_card_number" in keys else None,
        "payment_expiry": row["payment_expiry"] if "payment_expiry" in keys else None,
        "payment_cvc": row["payment_cvc"] if "payment_cvc" in keys else None,
        "payment_status": (row["payment_status"] if "payment_status" in keys and row["payment_status"] else "PAID"),
        "created_at": row["created_at"],
        "messages_count": int(row["messages_count"]) if "messages_count" in keys and row["messages_count"] is not None else 0,
        "handover_checkin_confirmed": bool(row["handover_checkin_confirmed"]) if "handover_checkin_confirmed" in keys else False,
        "handover_checkout_confirmed": bool(row["handover_checkout_confirmed"]) if "handover_checkout_confirmed" in keys else False,
    }
    if "vehicle_name" in keys:
        data["vehicle_name"] = row["vehicle_name"]
    if "vehicle_location" in keys:
        data["vehicle_location"] = row["vehicle_location"]
    if "owner_id" in keys:
        data["owner_id"] = int(row["owner_id"]) if row["owner_id"] is not None else None
    if "owner_name" in keys:
        data["owner_name"] = row["owner_name"]
    if "renter_name" in keys:
        data["renter_name"] = row["renter_name"]
    if "renter_email" in keys:
        data["renter_email"] = row["renter_email"]
    return data


def _row_to_message(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "message_id": int(row["message_id"]),
        "booking_id": int(row["booking_id"]),
        "sender_id": int(row["sender_id"]),
        "sender_name": row["sender_name"] if "sender_name" in row.keys() else None,
        "content": row["content"],
        "created_at": row["created_at"],
    }


def _row_to_handover(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        photos = json.loads(row["photos_json"] or "[]")
        if not isinstance(photos, list):
            photos = []
    except (ValueError, TypeError):
        photos = []
    renter_conf = bool(row["renter_confirmed"])
    host_conf = bool(row["host_confirmed"])
    return {
        "booking_id": int(row["booking_id"]),
        "phase": row["phase"],
        "mileage_km": int(row["mileage_km"]) if row["mileage_km"] is not None else None,
        "condition_notes": row["condition_notes"],
        "license_checked_by_host": bool(row["license_checked_by_host"]),
        "photos": photos,
        "renter_confirmed": renter_conf,
        "renter_confirmed_at": row["renter_confirmed_at"],
        "host_confirmed": host_conf,
        "host_confirmed_at": row["host_confirmed_at"],
        "both_confirmed": renter_conf and host_conf,
        "updated_at": row["updated_at"],
    }


def _seed_into_connection(conn: sqlite3.Connection) -> None:
    """Populate users, vehicles, bookings, and sample chat messages from `docs/sample-data/`."""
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
                "drivers_license_number": "CH-ADM-000001",
                "drivers_license_image": None,
            },
        )

    for user in users:
        email = user["email"].strip().lower()
        raw_password = DEMO_PASSWORDS.get(email, "demo1234")
        normalized_role = "admin" if user.get("role") == "admin" else "user"
        conn.execute(
            """
            INSERT INTO users (
                user_id, name, email, role, password_hash, is_active,
                drivers_license_number, drivers_license_image, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user["user_id"]),
                user["name"],
                email,
                normalized_role,
                hash_password(raw_password),
                1 if user.get("is_active", True) else 0,
                user.get("drivers_license_number"),
                user.get("drivers_license_image"),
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
                rental_days, total_price_chf, status, notes,
                drivers_license_number, drivers_license_image,
                payment_cardholder, payment_card_number, payment_expiry,
                payment_cvc, payment_status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                booking.get("drivers_license_number"),
                booking.get("drivers_license_image"),
                booking.get("payment_cardholder"),
                booking.get("payment_card_number"),
                booking.get("payment_expiry"),
                booking.get("payment_cvc"),
                booking.get("payment_status", "PAID"),
                booking.get("created_at", _utc_now_iso()),
            ),
        )

    for msg in SEED_MESSAGES:
        conn.execute(
            """
            INSERT INTO messages (booking_id, sender_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                int(msg["booking_id"]),
                int(msg["sender_id"]),
                msg["content"],
                msg["created_at"],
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
        conn.execute("DELETE FROM handover_protocols")
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM sessions")
        conn.execute("DELETE FROM bookings")
        conn.execute("DELETE FROM vehicles")
        conn.execute("DELETE FROM users")
        _seed_into_connection(conn)
    return load_store(db_path)


_BOOKING_SELECT_SQL = """
    SELECT
        b.*,
        (v.make || ' ' || v.model) AS vehicle_name,
        v.location AS vehicle_location,
        v.owner_id AS owner_id,
        o.name AS owner_name,
        r.name AS renter_name,
        r.email AS renter_email,
        (SELECT COUNT(*) FROM messages m WHERE m.booking_id = b.booking_id) AS messages_count,
        COALESCE(
            (
                SELECT CASE WHEN hp.renter_confirmed = 1 AND hp.host_confirmed = 1 THEN 1 ELSE 0 END
                FROM handover_protocols hp
                WHERE hp.booking_id = b.booking_id AND hp.phase = 'CHECK_IN'
            ),
            0
        ) AS handover_checkin_confirmed,
        COALESCE(
            (
                SELECT CASE WHEN hp.renter_confirmed = 1 AND hp.host_confirmed = 1 THEN 1 ELSE 0 END
                FROM handover_protocols hp
                WHERE hp.booking_id = b.booking_id AND hp.phase = 'CHECK_OUT'
            ),
            0
        ) AS handover_checkout_confirmed
    FROM bookings b
    LEFT JOIN vehicles v ON v.vehicle_id = b.vehicle_id
    LEFT JOIN users o ON o.user_id = v.owner_id
    LEFT JOIN users r ON r.user_id = b.renter_id
"""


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
            for row in conn.execute(f"{_BOOKING_SELECT_SQL} ORDER BY b.booking_id ASC").fetchall()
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
    drivers_license_number: Optional[str] = None,
    drivers_license_image: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    init_db(db_path)
    now = _utc_now_iso()
    normalized_role = "admin" if role == "admin" else "user"
    with get_connection(db_path) as conn:
        max_id = conn.execute("SELECT COALESCE(MAX(user_id), 0) FROM users").fetchone()[0]
        next_id = max(int(max_id) + 1, 50)
        conn.execute(
            """
            INSERT INTO users (
                user_id, name, email, role, password_hash, is_active,
                drivers_license_number, drivers_license_image, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_id,
                name.strip(),
                email.strip().lower(),
                normalized_role,
                password_hash,
                1 if is_active else 0,
                drivers_license_number,
                drivers_license_image,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (next_id,)).fetchone()
        return _row_to_user(row)


def update_user_record(
    user_id: int,
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
    name: Optional[str] = None,
    drivers_license_number: Any = ...,
    drivers_license_image: Any = ...,
    db_path: Path = DEFAULT_DB_PATH,
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    fields: List[str] = []
    params: List[Any] = []
    if role is not None:
        fields.append("role = ?")
        params.append("admin" if role == "admin" else "user")
    if is_active is not None:
        fields.append("is_active = ?")
        params.append(1 if is_active else 0)
    if name is not None:
        fields.append("name = ?")
        params.append(name.strip())
    if drivers_license_number is not ...:
        fields.append("drivers_license_number = ?")
        params.append(drivers_license_number)
    if drivers_license_image is not ...:
        fields.append("drivers_license_image = ?")
        params.append(drivers_license_image)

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
        rows = conn.execute(f"{_BOOKING_SELECT_SQL} ORDER BY b.booking_id DESC").fetchall()
        return [_row_to_booking(r) for r in rows]


def get_booking_row(booking_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"{_BOOKING_SELECT_SQL} WHERE b.booking_id = ?",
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
                rental_days, total_price_chf, status, notes,
                drivers_license_number, drivers_license_image,
                payment_cardholder, payment_card_number, payment_expiry,
                payment_cvc, payment_status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                data.get("drivers_license_number"),
                data.get("drivers_license_image"),
                data.get("payment_cardholder"),
                data.get("payment_card_number"),
                data.get("payment_expiry"),
                data.get("payment_cvc"),
                data.get("payment_status", "PAID"),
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


# ---------------------------------------------------------------------------
# 1-on-1 Booking Chat queries
# ---------------------------------------------------------------------------


def list_messages_for_booking(
    booking_id: int, db_path: Path = DEFAULT_DB_PATH
) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT m.*, u.name AS sender_name
            FROM messages m
            LEFT JOIN users u ON u.user_id = m.sender_id
            WHERE m.booking_id = ?
            ORDER BY m.message_id ASC
            """,
            (booking_id,),
        ).fetchall()
        return [_row_to_message(r) for r in rows]


def insert_message_row(
    booking_id: int, sender_id: int, content: str, created_at: str, db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO messages (booking_id, sender_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (booking_id, sender_id, content, created_at),
        )
        msg_id = cur.lastrowid
        row = conn.execute(
            """
            SELECT m.*, u.name AS sender_name
            FROM messages m
            LEFT JOIN users u ON u.user_id = m.sender_id
            WHERE m.message_id = ?
            """,
            (msg_id,),
        ).fetchone()
        assert row is not None
        return _row_to_message(row)


# ---------------------------------------------------------------------------
# Manual Handover Protocol queries
# ---------------------------------------------------------------------------


def get_handover_protocol_row(
    booking_id: int, phase: str, db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM handover_protocols
            WHERE booking_id = ? AND phase = ?
            """,
            (booking_id, phase),
        ).fetchone()
        return _row_to_handover(row) if row else None


def upsert_handover_protocol_row(
    booking_id: int,
    phase: str,
    mileage_km: Optional[int],
    condition_notes: Optional[str],
    license_checked_by_host: bool,
    photos: List[Dict[str, Any]],
    renter_confirmed: bool,
    renter_confirmed_at: Optional[str],
    host_confirmed: bool,
    host_confirmed_at: Optional[str],
    updated_at: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    init_db(db_path)
    photos_json = json.dumps(photos)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO handover_protocols (
                booking_id, phase, mileage_km, condition_notes,
                license_checked_by_host, photos_json,
                renter_confirmed, renter_confirmed_at,
                host_confirmed, host_confirmed_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(booking_id, phase) DO UPDATE SET
                mileage_km = excluded.mileage_km,
                condition_notes = excluded.condition_notes,
                license_checked_by_host = excluded.license_checked_by_host,
                photos_json = excluded.photos_json,
                renter_confirmed = excluded.renter_confirmed,
                renter_confirmed_at = excluded.renter_confirmed_at,
                host_confirmed = excluded.host_confirmed,
                host_confirmed_at = excluded.host_confirmed_at,
                updated_at = excluded.updated_at
            """,
            (
                booking_id,
                phase,
                mileage_km,
                condition_notes,
                1 if license_checked_by_host else 0,
                photos_json,
                1 if renter_confirmed else 0,
                renter_confirmed_at,
                1 if host_confirmed else 0,
                host_confirmed_at,
                updated_at,
            ),
        )
    saved = get_handover_protocol_row(booking_id, phase, db_path)
    assert saved is not None
    return saved
