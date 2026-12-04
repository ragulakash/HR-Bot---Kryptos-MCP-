import logging
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from config import Config

logger = logging.getLogger("database")

if not Config.DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not configured.")


class Base(DeclarativeBase):
    pass


engine = create_engine(
    Config.DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3}
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False
)


def get_db():
    """FastAPI database session dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_connection():
    """Verify database connectivity."""
    with engine.connect() as connection:
        return connection.execute(text("SELECT 1")).scalar_one()

