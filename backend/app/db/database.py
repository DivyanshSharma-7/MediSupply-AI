"""Database engine, session management, and safe additive SQLite initialization."""

from collections.abc import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

connect_args = (
    {"check_same_thread": False, "timeout": 15.0}
    if settings.database_url.startswith("sqlite")
    else {}
)

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    echo=False,
    future=True,
)


if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        """Enable foreign keys, WAL mode, and lock busy timeout for SQLite concurrency."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    """Base declarative class for SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and ensure cleanup."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_TRANSFER_PROPOSALS_ADDITIVE_COLUMNS: list[tuple[str, str]] = [
    ("batch_allocations_json", "TEXT"),
    ("approved_quantity", "INTEGER"),
    ("distance_km", "FLOAT NOT NULL DEFAULT 0.0"),
    ("estimated_transport_hours", "FLOAT NOT NULL DEFAULT 0.0"),
    ("priority_score", "FLOAT NOT NULL DEFAULT 0.0"),
    ("receiver_risk_before", "VARCHAR(32) NOT NULL DEFAULT 'HIGH'"),
    ("receiver_risk_after", "VARCHAR(32) NOT NULL DEFAULT 'SAFE'"),
    ("donor_stock_before", "INTEGER NOT NULL DEFAULT 0"),
    ("donor_stock_after", "INTEGER NOT NULL DEFAULT 0"),
    ("receiver_stock_before", "INTEGER NOT NULL DEFAULT 0"),
    ("receiver_stock_after", "INTEGER NOT NULL DEFAULT 0"),
    ("decision_notes", "TEXT"),
    ("is_system_generated", "BOOLEAN NOT NULL DEFAULT 1"),
    ("approved_at", "DATETIME"),
    ("rejected_at", "DATETIME"),
    ("completed_at", "DATETIME"),
]


def init_db() -> None:
    """Create missing tables and apply additive column migrations without dropping tables."""
    from app.db import models  # noqa: F401

    inspector = inspect(engine)
    if "transfer_proposals" in inspector.get_table_names():
        existing_cols = {col["name"] for col in inspector.get_columns("transfer_proposals")}
        missing = [
            (col_name, col_def)
            for col_name, col_def in _TRANSFER_PROPOSALS_ADDITIVE_COLUMNS
            if col_name not in existing_cols
        ]
        if missing:
            with engine.begin() as conn:
                for col_name, col_def in missing:
                    conn.execute(
                        text(f"ALTER TABLE transfer_proposals ADD COLUMN {col_name} {col_def}")
                    )
                # Preserve existing completed historical proposals as non-system-generated
                conn.execute(
                    text(
                        "UPDATE transfer_proposals SET is_system_generated = 0 "
                        "WHERE LOWER(status) = 'completed'"
                    )
                )

    Base.metadata.create_all(bind=engine)


def check_db_connection(db: Session) -> bool:
    """Verify database connectivity with a lightweight query."""
    result = db.execute(text("SELECT 1")).scalar()
    return result == 1
