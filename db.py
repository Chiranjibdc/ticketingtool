import secrets
import sqlite3
from pathlib import Path

from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "ticket_desk.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
ADMIN_CREDENTIALS_PATH = BASE_DIR / "ADMIN_CREDENTIALS.txt"

ADMIN_EMAIL = "admin@hubspot.local"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.execute(
        "INSERT OR IGNORE INTO rotation_state (id, last_agent_id) VALUES (1, NULL)"
    )
    conn.commit()
    _seed_admin(conn)
    conn.close()


def _seed_admin(conn):
    existing = conn.execute(
        "SELECT id FROM users WHERE role = 'admin' LIMIT 1"
    ).fetchone()
    if existing:
        return

    password = secrets.token_urlsafe(9)
    conn.execute(
        "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
        ("Admin", ADMIN_EMAIL, generate_password_hash(password)),
    )
    conn.commit()

    message = (
        "HubSpot Ticket Desk - initial admin account\n"
        "--------------------------------------------\n"
        f"Email:    {ADMIN_EMAIL}\n"
        f"Password: {password}\n\n"
        "Log in with this account, then register your own account and promote it to "
        "'admin' from the Admin > Users panel if you'd like a personal admin login. "
        "Delete this file once you've noted the credentials.\n"
    )
    ADMIN_CREDENTIALS_PATH.write_text(message, encoding="utf-8")
    print("\n" + message)
