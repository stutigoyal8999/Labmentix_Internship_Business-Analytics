"""Database connection helper: reads DATABASE_URL from the environment or .env."""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine

from src.config import ROOT


def get_engine():
    """Return a SQLAlchemy engine for DATABASE_URL (raises a clear error if unset)."""
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return create_engine(url, pool_pre_ping=True)
