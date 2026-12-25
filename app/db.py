
import os
from sqlmodel import SQLModel, create_engine, Session
from sqlalchemy import text

DB_URL = os.getenv("DATABASE_URL", "sqlite:///./twiggy.db")

connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite") else {}

engine = create_engine(DB_URL, connect_args=connect_args)


def init_db():
    SQLModel.metadata.create_all(engine)

    if DB_URL.startswith("sqlite"):
        with engine.connect() as conn:
            columns = conn.execute(
                text("PRAGMA table_info(dish)")
            ).fetchall()

            column_names = [column[1] for column in columns]

            if "is_available" not in column_names:
                conn.execute(
                    text(
                        "ALTER TABLE dish "
                        "ADD COLUMN is_available BOOLEAN NOT NULL DEFAULT 1"
                    )
                )
                conn.commit()


def session():
    return Session(engine)
