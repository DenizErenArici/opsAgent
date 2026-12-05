"""Veritabanı bağlantısı. Adres değişirse sadece config.py değişir."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL)
# Session = bir iş birimi: içindeki değişiklikler commit'te birlikte yazılır ya da hiç yazılmaz.
SessionLocal = sessionmaker(engine)
