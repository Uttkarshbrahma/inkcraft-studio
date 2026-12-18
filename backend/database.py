"""
SQLite + SQLAlchemy database models for Handwriting Packs and Glyphs.
"""

from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, create_engine, text
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "handwriting.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class HandwritingPack(Base):
    __tablename__ = "handwriting_packs"

    id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    style_dna_json = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    glyphs = relationship(
        "Glyph", back_populates="pack", cascade="all, delete-orphan"
    )


class Glyph(Base):
    __tablename__ = "glyphs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pack_id = Column(String, ForeignKey("handwriting_packs.id"), nullable=False, index=True)
    character = Column(String, nullable=False)
    variation_idx = Column(Integer, nullable=False)
    filename = Column(String, nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    baseline_offset = Column(Integer, default=0)

    pack = relationship("HandwritingPack", back_populates="glyphs")


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    # Migrate existing SQLite table if style_dna_json column is missing
    with engine.connect() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(handwriting_packs)")).fetchall()]
        if "style_dna_json" not in cols:
            conn.execute(text("ALTER TABLE handwriting_packs ADD COLUMN style_dna_json TEXT"))
            conn.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
