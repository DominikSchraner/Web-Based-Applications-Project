"""Dual-mode persistence layer for EasyDrive: Supabase PostgreSQL (`DATABASE_URL`) with automatic local SQLite fallback (`data/easydrive.db`)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, Generator, List, Optional, Sequence

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from app.auth import hash_password

_DATA_DIR_ENV = os.environ.get("DATA_DIR", "").strip()
DATA_DIR = Path(_DATA_DIR_ENV) if _DATA_DIR_ENV else Path(__file__).resolve().parent.parent / "data"
DEFAULT_DB_PATH = DATA_DIR / "easydrive.db"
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

CITY_DEFAULT_COORDS: Dict[str, tuple[float, float]] = {
    "basel": (47.5596, 7.5886),
    "zurich": (47.3769, 8.5417),
    "zürich": (47.3769, 8.5417),
    "bern": (46.9480, 7.4474),
    "geneva": (46.2044, 6.1432),
    "genève": (46.2044, 6.1432),
    "lausanne": (46.5197, 6.6323),
    "lucerne": (47.0502, 8.3093),
    "luzern": (47.0502, 8.3093),
    "lugano": (46.0037, 8.9511),
    "winterthur": (47.4988, 8.7237),
    "st. gallen": (47.4245, 9.3767),
    "zug": (47.1662, 8.5155),
}


def _coords_for_location(location: str, vehicle_id: int = 0) -> tuple[float, float]:
    base_lat, base_lng = CITY_DEFAULT_COORDS.get(location.strip().lower(), (47.5596, 7.5886))
    # Slight deterministic offset for newly added cars in the same city so pins don't overlap
    if vehicle_id:
        offset_lat = ((vehicle_id * 7) % 11 - 5) * 0.0025
        offset_lng = ((vehicle_id * 13) % 11 - 5) * 0.003
        return round(base_lat + offset_lat, 5), round(base_lng + offset_lng, 5)
    return base_lat, base_lng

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


def _get_database_url() -> str:
    return os.getenv("DATABASE_URL", "").strip()


def is_postgres_active(db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Return True when DATABASE_URL points to PostgreSQL (e.g. Supabase) and default DB is requested."""
    url = _get_database_url()
    return db_path == DEFAULT_DB_PATH and url.startswith(("postgres://", "postgresql://"))


def get_db_backend_name(db_path: Path = DEFAULT_DB_PATH) -> str:
    if is_postgres_active(db_path):
        return "PostgreSQL (Supabase)"
    return "SQLite (data/easydrive.db)"


class _PgRow(dict):
    """Dict-like row that also supports integer indexing like sqlite3.Row (e.g. row[0])."""

    def __init__(self, mapping: Dict[str, Any]):
        super().__init__(mapping)
        self._values = list(mapping.values())

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


_PG_AUTOINCREMENT_PK = {
    "messages": "message_id",
    "reviews": "review_id",
    "vehicle_blocked_dates": "block_id",
    "notifications": "notification_id",
    "handover_protocols": "protocol_id",
}


class _PgCursorWrapper:
    def __init__(self, cur: Any, lastrowid: Optional[int] = None):
        self._cur = cur
        self.lastrowid = lastrowid
        self.rowcount = cur.rowcount

    def fetchone(self) -> Optional[_PgRow]:
        row = self._cur.fetchone()
        return _PgRow(row) if row is not None else None

    def fetchall(self) -> List[_PgRow]:
        return [_PgRow(r) for r in self._cur.fetchall()]


class _PgConnectionWrapper:
    """Thin compatibility wrapper around psycopg so existing SQLite queries run cleanly on Supabase PostgreSQL."""

    is_postgres = True

    def __init__(self, raw_conn: Any):
        self._conn = raw_conn

    @staticmethod
    def _translate_sql(sql: str) -> tuple[str, Optional[str]]:
        pg_sql = sql.replace("?", "%s")
        returning_pk: Optional[str] = None
        m = re.match(r"^\s*INSERT\s+INTO\s+([a-zA-Z_]+)\b", pg_sql, re.IGNORECASE)
        if m and "RETURNING" not in pg_sql.upper():
            table = m.group(1).lower()
            if table in _PG_AUTOINCREMENT_PK:
                returning_pk = _PG_AUTOINCREMENT_PK[table]
                pg_sql = f"{pg_sql.rstrip().rstrip(';')} RETURNING {returning_pk}"
        return pg_sql, returning_pk

    def execute(self, sql: str, params: Sequence[Any] = ()) -> _PgCursorWrapper:
        pg_sql, returning_pk = self._translate_sql(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, tuple(params) if params else None)
        lastrowid: Optional[int] = None
        if returning_pk:
            row = cur.fetchone()
            if row is not None:
                lastrowid = int(row[returning_pk])
        return _PgCursorWrapper(cur, lastrowid=lastrowid)

    def executescript(self, script: str) -> None:
        cur = self._conn.cursor()
        for stmt in script.split(";"):
            cleaned = stmt.strip()
            if cleaned:
                cur.execute(cleaned)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


@contextmanager
def get_connection(db_path: Path = DEFAULT_DB_PATH) -> Generator[Any, None, None]:
    """Open a Supabase PostgreSQL connection when DATABASE_URL is set, otherwise local SQLite."""
    if is_postgres_active(db_path):
        import psycopg
        from psycopg.rows import dict_row

        raw_url = _get_database_url()
        if raw_url.startswith("postgres://"):
            raw_url = "postgresql://" + raw_url[len("postgres://") :]
        raw_conn = psycopg.connect(raw_url, row_factory=dict_row)
        conn: Any = _PgConnectionWrapper(raw_conn)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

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


def _create_schema_pg(conn: Any) -> None:
    """Create EasyDrive relational tables and indexes on PostgreSQL (Supabase)."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'admin')),
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            is_host INTEGER NOT NULL DEFAULT 0,
            drivers_license_number TEXT,
            drivers_license_image TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vehicles (
            vehicle_id INTEGER PRIMARY KEY,
            owner_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            make TEXT NOT NULL,
            model TEXT NOT NULL,
            year INTEGER NOT NULL,
            license_plate TEXT NOT NULL,
            location TEXT NOT NULL,
            pickup_address TEXT,
            latitude DOUBLE PRECISION,
            longitude DOUBLE PRECISION,
            category TEXT NOT NULL DEFAULT 'Compact',
            transmission TEXT NOT NULL DEFAULT 'automatic',
            fuel_type TEXT NOT NULL DEFAULT 'electric',
            seats INTEGER NOT NULL DEFAULT 5,
            daily_rate_chf DOUBLE PRECISION NOT NULL CHECK(daily_rate_chf > 0),
            is_active INTEGER NOT NULL DEFAULT 1,
            rating DOUBLE PRECISION NOT NULL DEFAULT 5.0,
            image_url TEXT,
            photos_json TEXT NOT NULL DEFAULT '[]',
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS bookings (
            booking_id INTEGER PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            renter_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            rental_days INTEGER NOT NULL,
            total_price_chf DOUBLE PRECISION NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('PENDING', 'CONFIRMED', 'CANCELLED', 'COMPLETED')),
            notes TEXT,
            drivers_license_number TEXT,
            drivers_license_image TEXT,
            payment_cardholder TEXT,
            payment_card_number TEXT,
            payment_expiry TEXT,
            payment_cvc TEXT,
            payment_status TEXT NOT NULL DEFAULT 'PAID',
            refund_amount_chf DOUBLE PRECISION NOT NULL DEFAULT 0.0,
            cancellation_policy_applied TEXT,
            cancelled_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS messages (
            message_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            booking_id INTEGER NOT NULL REFERENCES bookings(booking_id) ON DELETE CASCADE,
            sender_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            content TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reviews (
            review_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            booking_id INTEGER NOT NULL UNIQUE REFERENCES bookings(booking_id) ON DELETE CASCADE,
            vehicle_id INTEGER NOT NULL REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            renter_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            comment TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vehicle_blocked_dates (
            block_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            reason TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notifications (
            notification_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            booking_id INTEGER,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS handover_protocols (
            protocol_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            booking_id INTEGER NOT NULL REFERENCES bookings(booking_id) ON DELETE CASCADE,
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
            UNIQUE(booking_id, phase)
        );

        CREATE INDEX IF NOT EXISTS idx_vehicles_location ON vehicles(location);
        CREATE INDEX IF NOT EXISTS idx_vehicles_owner ON vehicles(owner_id);
        CREATE INDEX IF NOT EXISTS idx_bookings_vehicle ON bookings(vehicle_id);
        CREATE INDEX IF NOT EXISTS idx_bookings_renter ON bookings(renter_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_messages_booking ON messages(booking_id);
        CREATE INDEX IF NOT EXISTS idx_handover_booking ON handover_protocols(booking_id);

        ALTER TABLE users ADD COLUMN IF NOT EXISTS is_host INTEGER NOT NULL DEFAULT 0;
        UPDATE users SET is_host = 1 WHERE role = 'admin' OR user_id IN (SELECT DISTINCT owner_id FROM vehicles);
        """
    )


def _create_schema(conn: Any) -> None:
    """Create EasyDrive relational tables and indexes if they do not exist."""
    if getattr(conn, "is_postgres", False):
        _create_schema_pg(conn)
        return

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
            is_host INTEGER NOT NULL DEFAULT 0,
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
            pickup_address TEXT,
            latitude REAL,
            longitude REAL,
            category TEXT NOT NULL DEFAULT 'Compact',
            transmission TEXT NOT NULL DEFAULT 'automatic',
            fuel_type TEXT NOT NULL DEFAULT 'electric',
            seats INTEGER NOT NULL DEFAULT 5,
            daily_rate_chf REAL NOT NULL CHECK(daily_rate_chf > 0),
            is_active INTEGER NOT NULL DEFAULT 1,
            rating REAL NOT NULL DEFAULT 5.0,
            image_url TEXT,
            photos_json TEXT NOT NULL DEFAULT '[]',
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
            refund_amount_chf REAL NOT NULL DEFAULT 0.0,
            cancellation_policy_applied TEXT,
            cancelled_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            FOREIGN KEY (renter_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            message_id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES bookings(booking_id) ON DELETE CASCADE,
            FOREIGN KEY (sender_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL UNIQUE,
            vehicle_id INTEGER NOT NULL,
            renter_id INTEGER NOT NULL,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            comment TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES bookings(booking_id) ON DELETE CASCADE,
            FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
            FOREIGN KEY (renter_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vehicle_blocked_dates (
            block_id INTEGER PRIMARY KEY AUTOINCREMENT,
            vehicle_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            reason TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notifications (
            notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            booking_id INTEGER,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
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

    _ensure_column(conn, "vehicles", "pickup_address", "TEXT")
    _ensure_column(conn, "vehicles", "latitude", "REAL")
    _ensure_column(conn, "vehicles", "longitude", "REAL")
    _ensure_column(conn, "vehicles", "category", "TEXT NOT NULL DEFAULT 'Compact'")
    _ensure_column(conn, "vehicles", "rating", "REAL NOT NULL DEFAULT 5.0")
    _ensure_column(conn, "vehicles", "image_url", "TEXT")
    _ensure_column(conn, "vehicles", "photos_json", "TEXT NOT NULL DEFAULT '[]'")
    _ensure_column(conn, "vehicles", "description", "TEXT")

    _ensure_column(conn, "bookings", "drivers_license_number", "TEXT")
    _ensure_column(conn, "bookings", "drivers_license_image", "TEXT")
    _ensure_column(conn, "bookings", "payment_cardholder", "TEXT")
    _ensure_column(conn, "bookings", "payment_card_number", "TEXT")
    _ensure_column(conn, "bookings", "payment_expiry", "TEXT")
    _ensure_column(conn, "bookings", "payment_cvc", "TEXT")
    _ensure_column(conn, "bookings", "payment_status", "TEXT NOT NULL DEFAULT 'PAID'")
    _ensure_column(conn, "bookings", "refund_amount_chf", "REAL NOT NULL DEFAULT 0.0")
    _ensure_column(conn, "bookings", "cancellation_policy_applied", "TEXT")
    _ensure_column(conn, "bookings", "cancelled_at", "TEXT")
    _ensure_column(conn, "users", "is_host", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "messages", "is_read", "INTEGER NOT NULL DEFAULT 0")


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
        "is_host": bool(row["is_host"]) if "is_host" in row.keys() else False,
        "drivers_license_number": dl_number,
        "drivers_license_image": dl_image,
        "has_drivers_license": bool((dl_number and str(dl_number).strip()) or (dl_image and str(dl_image).strip())),
        "created_at": row["created_at"],
    }
    if include_hash:
        data["password_hash"] = row["password_hash"]
    return data


def _row_to_vehicle(row: sqlite3.Row) -> Dict[str, Any]:
    keys = row.keys()
    raw_lat = row["latitude"] if "latitude" in keys else None
    raw_lng = row["longitude"] if "longitude" in keys else None
    if raw_lat is None or raw_lng is None:
        lat, lng = _coords_for_location(row["location"], int(row["vehicle_id"]))
    else:
        lat, lng = float(raw_lat), float(raw_lng)
    pickup_addr = row["pickup_address"] if "pickup_address" in keys and row["pickup_address"] else f"City Center, {row['location']}"
    raw_photos = row["photos_json"] if "photos_json" in keys else "[]"
    try:
        photos = json.loads(raw_photos or "[]")
        if not isinstance(photos, list):
            photos = []
    except (ValueError, TypeError):
        photos = []
    img_url = row["image_url"]
    if not photos and img_url:
        photos = [img_url]
    elif photos and not img_url:
        img_url = photos[0]

    reviews_count = int(row["reviews_count"]) if "reviews_count" in keys and row["reviews_count"] is not None else 0
    avg_review = row["avg_review_rating"] if "avg_review_rating" in keys else None
    computed_rating = (
        round(float(avg_review), 2)
        if avg_review is not None and reviews_count > 0
        else (float(row["rating"]) if "rating" in keys and row["rating"] is not None else 5.0)
    )

    data: Dict[str, Any] = {
        "vehicle_id": int(row["vehicle_id"]),
        "owner_id": int(row["owner_id"]),
        "make": row["make"],
        "model": row["model"],
        "year": int(row["year"]),
        "license_plate": row["license_plate"],
        "location": row["location"],
        "pickup_address": pickup_addr,
        "latitude": lat,
        "longitude": lng,
        "category": row["category"] or "Compact",
        "transmission": row["transmission"],
        "fuel_type": row["fuel_type"],
        "seats": int(row["seats"]),
        "daily_rate_chf": float(row["daily_rate_chf"]),
        "is_active": bool(row["is_active"]),
        "rating": computed_rating,
        "reviews_count": reviews_count,
        "image_url": img_url,
        "photos": photos,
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
        "refund_amount_chf": float(row["refund_amount_chf"]) if "refund_amount_chf" in keys and row["refund_amount_chf"] is not None else 0.0,
        "cancellation_policy_applied": row["cancellation_policy_applied"] if "cancellation_policy_applied" in keys else None,
        "cancelled_at": row["cancelled_at"] if "cancelled_at" in keys else None,
        "created_at": row["created_at"],
        "messages_count": int(row["messages_count"]) if "messages_count" in keys and row["messages_count"] is not None else 0,
        "unread_messages_count": int(row["unread_messages_count"]) if "unread_messages_count" in keys and row["unread_messages_count"] is not None else 0,
        "has_review": bool(row["has_review"]) if "has_review" in keys else False,
        "handover_checkin_confirmed": bool(row["handover_checkin_confirmed"]) if "handover_checkin_confirmed" in keys else False,
        "handover_checkout_confirmed": bool(row["handover_checkout_confirmed"]) if "handover_checkout_confirmed" in keys else False,
        "handover_checkin_renter_confirmed": bool(row["handover_checkin_renter_confirmed"]) if "handover_checkin_renter_confirmed" in keys else False,
        "handover_checkin_host_confirmed": bool(row["handover_checkin_host_confirmed"]) if "handover_checkin_host_confirmed" in keys else False,
        "handover_checkout_renter_confirmed": bool(row["handover_checkout_renter_confirmed"]) if "handover_checkout_renter_confirmed" in keys else False,
        "handover_checkout_host_confirmed": bool(row["handover_checkout_host_confirmed"]) if "handover_checkout_host_confirmed" in keys else False,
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

    owner_ids_with_vehicles = {int(v["owner_id"]) for v in vehicles}
    for user in users:
        email = user["email"].strip().lower()
        raw_password = DEMO_PASSWORDS.get(email, "demo1234")
        normalized_role = "admin" if user.get("role") == "admin" else "user"
        uid = int(user["user_id"])
        seeded_is_host = bool(user.get("is_host")) or normalized_role == "admin" or uid in owner_ids_with_vehicles
        conn.execute(
            """
            INSERT INTO users (
                user_id, name, email, role, password_hash, is_active, is_host,
                drivers_license_number, drivers_license_image, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                user["name"],
                email,
                normalized_role,
                hash_password(raw_password),
                1 if user.get("is_active", True) else 0,
                1 if seeded_is_host else 0,
                user.get("drivers_license_number"),
                user.get("drivers_license_image"),
                user.get("created_at", DEFAULT_SEED_CREATED_AT),
            ),
        )

    for vehicle in vehicles:
        default_lat, default_lng = _coords_for_location(vehicle["location"], int(vehicle["vehicle_id"]))
        conn.execute(
            """
            INSERT INTO vehicles (
                vehicle_id, owner_id, make, model, year, license_plate,
                location, pickup_address, latitude, longitude,
                category, transmission, fuel_type, seats,
                daily_rate_chf, is_active, rating, image_url, description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(vehicle["vehicle_id"]),
                int(vehicle["owner_id"]),
                vehicle["make"],
                vehicle["model"],
                int(vehicle["year"]),
                vehicle["license_plate"],
                vehicle["location"],
                vehicle.get("pickup_address") or f"City Center, {vehicle['location']}",
                float(vehicle["latitude"]) if vehicle.get("latitude") is not None else default_lat,
                float(vehicle["longitude"]) if vehicle.get("longitude") is not None else default_lng,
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
        else:
            # Backfill pickup_address & coordinates on existing rows if newly migrated
            missing = conn.execute(
                "SELECT vehicle_id, location FROM vehicles WHERE latitude IS NULL OR longitude IS NULL"
            ).fetchall()
            if missing:
                seed_lookup: Dict[int, Dict[str, Any]] = {}
                v_path = SAMPLE_DATA_DIR / "vehicles.json"
                if v_path.exists():
                    with v_path.open("r", encoding="utf-8") as vf:
                        for sv in json.load(vf):
                            seed_lookup[int(sv["vehicle_id"])] = sv
                for row in missing:
                    vid = int(row["vehicle_id"])
                    sv = seed_lookup.get(vid, {})
                    d_lat, d_lng = _coords_for_location(row["location"], vid)
                    lat = float(sv["latitude"]) if sv.get("latitude") is not None else d_lat
                    lng = float(sv["longitude"]) if sv.get("longitude") is not None else d_lng
                    addr = sv.get("pickup_address") or f"City Center, {row['location']}"
                    conn.execute(
                        "UPDATE vehicles SET pickup_address = ?, latitude = ?, longitude = ? WHERE vehicle_id = ?",
                        (addr, lat, lng, vid),
                    )


ensure_db_initialized = init_db


def reset_store(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Reset the SQLite database (`data/easydrive.db`) to the initial demo dataset."""
    with get_connection(db_path) as conn:
        _create_schema(conn)
        conn.execute("DELETE FROM notifications")
        conn.execute("DELETE FROM reviews")
        conn.execute("DELETE FROM vehicle_blocked_dates")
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
        (SELECT COUNT(*) FROM reviews rv WHERE rv.booking_id = b.booking_id) AS has_review,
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
        ) AS handover_checkout_confirmed,
        COALESCE(
            (SELECT hp.renter_confirmed FROM handover_protocols hp WHERE hp.booking_id = b.booking_id AND hp.phase = 'CHECK_IN'),
            0
        ) AS handover_checkin_renter_confirmed,
        COALESCE(
            (SELECT hp.host_confirmed FROM handover_protocols hp WHERE hp.booking_id = b.booking_id AND hp.phase = 'CHECK_IN'),
            0
        ) AS handover_checkin_host_confirmed,
        COALESCE(
            (SELECT hp.renter_confirmed FROM handover_protocols hp WHERE hp.booking_id = b.booking_id AND hp.phase = 'CHECK_OUT'),
            0
        ) AS handover_checkout_renter_confirmed,
        COALESCE(
            (SELECT hp.host_confirmed FROM handover_protocols hp WHERE hp.booking_id = b.booking_id AND hp.phase = 'CHECK_OUT'),
            0
        ) AS handover_checkout_host_confirmed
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
    is_host: bool = False,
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
                user_id, name, email, role, password_hash, is_active, is_host,
                drivers_license_number, drivers_license_image, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_id,
                name.strip(),
                email.strip().lower(),
                normalized_role,
                password_hash,
                1 if is_active else 0,
                1 if (is_host or normalized_role == "admin") else 0,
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
    is_host: Optional[bool] = None,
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
    if is_host is not None:
        fields.append("is_host = ?")
        params.append(1 if is_host else 0)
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
                ) AS active_bookings_count,
                (SELECT COUNT(*) FROM reviews rv WHERE rv.vehicle_id = v.vehicle_id) AS reviews_count,
                (SELECT AVG(rv.rating) FROM reviews rv WHERE rv.vehicle_id = v.vehicle_id) AS avg_review_rating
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
                ) AS active_bookings_count,
                (SELECT COUNT(*) FROM reviews rv WHERE rv.vehicle_id = v.vehicle_id) AS reviews_count,
                (SELECT AVG(rv.rating) FROM reviews rv WHERE rv.vehicle_id = v.vehicle_id) AS avg_review_rating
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
        loc = data["location"].strip()
        default_lat, default_lng = _coords_for_location(loc, next_id)
        lat = float(data["latitude"]) if data.get("latitude") is not None else default_lat
        lng = float(data["longitude"]) if data.get("longitude") is not None else default_lng
        pickup_address = (data.get("pickup_address") or "").strip() or f"City Center, {loc}"
        photos = [p for p in (data.get("photos") or []) if isinstance(p, str) and p.strip()]
        img_url = data.get("image_url") or (photos[0] if photos else None)
        if not photos and img_url:
            photos = [img_url]
        conn.execute(
            """
            INSERT INTO vehicles (
                vehicle_id, owner_id, make, model, year, license_plate,
                location, pickup_address, latitude, longitude,
                category, transmission, fuel_type, seats,
                daily_rate_chf, is_active, rating, image_url, photos_json, description
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_id,
                int(data["owner_id"]),
                data["make"].strip(),
                data["model"].strip(),
                int(data["year"]),
                data["license_plate"].strip(),
                loc,
                pickup_address,
                lat,
                lng,
                data.get("category", "Compact"),
                data.get("transmission", "automatic"),
                data.get("fuel_type", "electric"),
                int(data.get("seats", 5)),
                float(data["daily_rate_chf"]),
                1 if data.get("is_active", True) else 0,
                float(data.get("rating", 5.0)),
                img_url,
                json.dumps(photos),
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
        "pickup_address",
        "latitude",
        "longitude",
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
        if key == "photos" and isinstance(value, list):
            cleaned = [p for p in value if isinstance(p, str) and p.strip()]
            fields.append("photos_json = ?")
            params.append(json.dumps(cleaned))
            if cleaned and "image_url" not in updates:
                fields.append("image_url = ?")
                params.append(cleaned[0])
            continue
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


# ---------------------------------------------------------------------------
# Cancellation & Refund Updates
# ---------------------------------------------------------------------------


def update_booking_cancellation_row(
    booking_id: int,
    payment_status: str,
    refund_amount_chf: float,
    policy_note: str,
    cancelled_at: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE bookings
            SET status = 'CANCELLED',
                payment_status = ?,
                refund_amount_chf = ?,
                cancellation_policy_applied = ?,
                cancelled_at = ?
            WHERE booking_id = ?
            """,
            (payment_status, float(refund_amount_chf), policy_note, cancelled_at, booking_id),
        )
        if cur.rowcount == 0:
            return None
    return get_booking_row(booking_id, db_path)


# ---------------------------------------------------------------------------
# Post-Trip Reviews & Ratings queries
# ---------------------------------------------------------------------------


def _row_to_review(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "review_id": int(row["review_id"]),
        "booking_id": int(row["booking_id"]),
        "vehicle_id": int(row["vehicle_id"]),
        "renter_id": int(row["renter_id"]),
        "renter_name": row["renter_name"] if "renter_name" in row.keys() else None,
        "rating": int(row["rating"]),
        "comment": row["comment"],
        "created_at": row["created_at"],
    }


def get_review_by_booking(booking_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT rv.*, u.name AS renter_name
            FROM reviews rv
            LEFT JOIN users u ON u.user_id = rv.renter_id
            WHERE rv.booking_id = ?
            """,
            (booking_id,),
        ).fetchone()
        return _row_to_review(row) if row else None


def list_reviews_for_vehicle(vehicle_id: int, db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT rv.*, u.name AS renter_name
            FROM reviews rv
            LEFT JOIN users u ON u.user_id = rv.renter_id
            WHERE rv.vehicle_id = ?
            ORDER BY rv.review_id DESC
            """,
            (vehicle_id,),
        ).fetchall()
        return [_row_to_review(r) for r in rows]


def insert_review_row(
    booking_id: int,
    vehicle_id: int,
    renter_id: int,
    rating: int,
    comment: Optional[str],
    created_at: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO reviews (booking_id, vehicle_id, renter_id, rating, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (booking_id, vehicle_id, renter_id, int(rating), comment, created_at),
        )
        # Update cached vehicle average rating
        avg_row = conn.execute(
            "SELECT AVG(rating) AS avg_r FROM reviews WHERE vehicle_id = ?", (vehicle_id,)
        ).fetchone()
        if avg_row and avg_row["avg_r"] is not None:
            conn.execute(
                "UPDATE vehicles SET rating = ? WHERE vehicle_id = ?",
                (round(float(avg_row["avg_r"]), 2), vehicle_id),
            )
    saved = get_review_by_booking(booking_id, db_path)
    assert saved is not None
    return saved


# ---------------------------------------------------------------------------
# Host Blocked Dates queries
# ---------------------------------------------------------------------------


def list_blocked_dates_for_vehicle(
    vehicle_id: int, db_path: Path = DEFAULT_DB_PATH
) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM vehicle_blocked_dates
            WHERE vehicle_id = ?
            ORDER BY start_date ASC
            """,
            (vehicle_id,),
        ).fetchall()
        return [
            {
                "block_id": int(r["block_id"]),
                "vehicle_id": int(r["vehicle_id"]),
                "start_date": r["start_date"],
                "end_date": r["end_date"],
                "reason": r["reason"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def list_all_blocked_dates(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM vehicle_blocked_dates").fetchall()
        return [
            {
                "block_id": int(r["block_id"]),
                "vehicle_id": int(r["vehicle_id"]),
                "start_date": r["start_date"],
                "end_date": r["end_date"],
                "reason": r["reason"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def insert_blocked_date_row(
    vehicle_id: int,
    start_date: str,
    end_date: str,
    reason: Optional[str],
    created_at: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO vehicle_blocked_dates (vehicle_id, start_date, end_date, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (vehicle_id, start_date, end_date, reason, created_at),
        )
        block_id = int(cur.lastrowid)
    return {
        "block_id": block_id,
        "vehicle_id": vehicle_id,
        "start_date": start_date,
        "end_date": end_date,
        "reason": reason,
        "created_at": created_at,
    }


def delete_blocked_date_row(
    block_id: int, vehicle_id: int, db_path: Path = DEFAULT_DB_PATH
) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM vehicle_blocked_dates WHERE block_id = ? AND vehicle_id = ?",
            (block_id, vehicle_id),
        )
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Unread Chat Messages & In-App Notifications queries
# ---------------------------------------------------------------------------


def mark_booking_messages_read_for_user(
    booking_id: int, viewer_user_id: int, db_path: Path = DEFAULT_DB_PATH
) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE messages SET is_read = 1 WHERE booking_id = ? AND sender_id != ?",
            (booking_id, viewer_user_id),
        )


def get_unread_message_counts_for_user(
    viewer_user_id: int, db_path: Path = DEFAULT_DB_PATH
) -> Dict[int, int]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT booking_id, COUNT(*) AS cnt
            FROM messages
            WHERE is_read = 0 AND sender_id != ?
            GROUP BY booking_id
            """,
            (viewer_user_id,),
        ).fetchall()
        return {int(r["booking_id"]): int(r["cnt"]) for r in rows}


def create_notification_row(
    user_id: int,
    notif_type: str,
    title: str,
    message: str,
    booking_id: Optional[int] = None,
    created_at: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    init_db(db_path)
    ts = created_at or _utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO notifications (user_id, type, title, message, booking_id, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, notif_type, title, message, booking_id, ts),
        )
        nid = int(cur.lastrowid)
    return {
        "notification_id": nid,
        "user_id": user_id,
        "type": notif_type,
        "title": title,
        "message": message,
        "booking_id": booking_id,
        "is_read": False,
        "created_at": ts,
    }


def list_notifications_for_user(
    user_id: int, db_path: Path = DEFAULT_DB_PATH
) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM notifications
            WHERE user_id = ?
            ORDER BY notification_id DESC
            LIMIT 30
            """,
            (user_id,),
        ).fetchall()
        return [
            {
                "notification_id": int(r["notification_id"]),
                "user_id": int(r["user_id"]),
                "type": r["type"],
                "title": r["title"],
                "message": r["message"],
                "booking_id": int(r["booking_id"]) if r["booking_id"] is not None else None,
                "is_read": bool(r["is_read"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def mark_notification_read_row(
    notification_id: int, user_id: int, db_path: Path = DEFAULT_DB_PATH
) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE notification_id = ? AND user_id = ?",
            (notification_id, user_id),
        )
        return cur.rowcount > 0


def mark_all_notifications_read_row(user_id: int, db_path: Path = DEFAULT_DB_PATH) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))
