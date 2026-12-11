import atexit
import os

import bcrypt
import streamlit as st
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Load local environment variables from .env (harmless on Streamlit Cloud)
load_dotenv()

# Streamlit Cloud Secrets first, then fall back to local .env
try:
    DATABASE_URL = st.secrets["DATABASE_URL"]
except Exception:  # CHANGED: was (KeyError, FileNotFoundError)
    DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError(
        "DATABASE_URL is missing from Streamlit Secrets or local .env"
    )

# Create PostgreSQL connection pool
pool = ConnectionPool(
    conninfo=DATABASE_URL,
    min_size=1,
    max_size=10,
    max_idle=60,   # NEW: close idle connections before Neon drops them
    timeout=30,    # NEW: allow time for Neon cold start
    kwargs={
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": dict_row,
    },
    check=ConnectionPool.check_connection,
    open=True,
)

atexit.register(pool.close)


def run(query, params=()):
    with pool.connection() as conn:
        cursor = conn.execute(query, params)
        return cursor.fetchall() if cursor.description else []


run("""
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL
    )
""")

run("""
    CREATE TABLE IF NOT EXISTS chat_threads (
        thread_id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
""")


def create_user(username, password):
    """Return False if the username is already taken."""
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    rows = run(
        "INSERT INTO users (username, password_hash) VALUES (%s, %s) "
        "ON CONFLICT (username) DO NOTHING RETURNING id",
        (username, hashed),
    )
    return bool(rows)


def verify_user(username, password):
    """Return the user's ID, or None if the login is wrong."""
    rows = run(
        "SELECT id, password_hash FROM users WHERE username = %s",
        (username,),
    )
    secret = password.encode()

    if rows and len(secret) <= 72:
        if bcrypt.checkpw(secret, rows[0]["password_hash"].encode()):
            return rows[0]["id"]

    return None


def get_threads(user_id):
    return run(
        "SELECT thread_id, title FROM chat_threads "
        "WHERE user_id = %s ORDER BY updated_at DESC",
        (user_id,),
    )


def save_thread(user_id, thread_id, title):
    """Create the chat, or move an existing one to the top."""
    run(
        "INSERT INTO chat_threads (thread_id, user_id, title) VALUES (%s, %s, %s) "
        "ON CONFLICT (thread_id) DO UPDATE SET updated_at = now() "
        "WHERE chat_threads.user_id = EXCLUDED.user_id",
        (thread_id, user_id, title),
    )


def rename_thread(user_id, thread_id, title):
    run(
        "UPDATE chat_threads SET title = %s WHERE thread_id = %s AND user_id = %s",
        (title, thread_id, user_id),
    )


def delete_thread(user_id, thread_id):
    """Return True only if this user owned the chat."""
    return bool(run(
        "DELETE FROM chat_threads WHERE thread_id = %s AND user_id = %s "
        "RETURNING thread_id",
        (thread_id, user_id),
    ))