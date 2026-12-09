"""Session factory and the per-request `get_db` dependency."""
from sqlalchemy.orm import sessionmaker

from .connection import engine

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
