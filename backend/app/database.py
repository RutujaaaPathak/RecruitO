import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import load_env

load_env()

DATABASE_URL = os.getenv("DATABASE_URL")

# A restart of PostgreSQL must not fail the next requests with a dead connection.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()