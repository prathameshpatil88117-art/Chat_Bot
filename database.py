import atexit
import os
from datetime import datetime

import bcrypt
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import ForeignKey, Integer, Text, DateTime, create_engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing from .env")


def _to_sqlalchemy_url(url):
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


engine = create_engine(
    _to_sqlalchemy_url(DATABASE_URL),
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    connect_args={"prepare_threshold": None},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class User(Base):

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)


class ChatThread(Base):

    __tablename__ = "chat_threads"

    thread_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


Base.metadata.create_all(engine)


checkpoint_pool = ConnectionPool(
    conninfo=DATABASE_URL,
    min_size=1,
    max_size=10,
    kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    check=ConnectionPool.check_connection,
    open=True,
)
atexit.register(checkpoint_pool.close)


def create_user(username, password):
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    stmt = (
        pg_insert(User)
        .values(username=username, password_hash=hashed)
        .on_conflict_do_nothing(index_elements=["username"])
        .returning(User.id)
    )
    with SessionLocal.begin() as session:
        return session.execute(stmt).first() is not None


def verify_user(username, password):
    with SessionLocal() as session:
        row = session.execute(
            select(User.id, User.password_hash).where(User.username == username)
        ).first()

    secret = password.encode()
    if row and len(secret) <= 72:
        if bcrypt.checkpw(secret, row.password_hash.encode()):
            return row.id
    return None


def get_threads(user_id):
    with SessionLocal() as session:
        rows = session.execute(
            select(ChatThread.thread_id, ChatThread.title)
            .where(ChatThread.user_id == user_id)
            .order_by(ChatThread.updated_at.desc())
        ).all()
    return [{"thread_id": r.thread_id, "title": r.title} for r in rows]


def save_thread(user_id, thread_id, title):
    stmt = (
        pg_insert(ChatThread)
        .values(thread_id=thread_id, user_id=user_id, title=title)
        .on_conflict_do_update(
            index_elements=["thread_id"],
            set_={"updated_at": func.now()},
            where=ChatThread.user_id == user_id,
        )
    )
    with SessionLocal.begin() as session:
        session.execute(stmt)


def rename_thread(user_id, thread_id, title):
    with SessionLocal.begin() as session:
        session.execute(
            update(ChatThread)
            .where(ChatThread.thread_id == thread_id, ChatThread.user_id == user_id)
            .values(title=title)
        )


def delete_thread(user_id, thread_id):
    stmt = (
        delete(ChatThread)
        .where(ChatThread.thread_id == thread_id, ChatThread.user_id == user_id)
        .returning(ChatThread.thread_id)
    )
    with SessionLocal.begin() as session:
        return session.execute(stmt).first() is not None
