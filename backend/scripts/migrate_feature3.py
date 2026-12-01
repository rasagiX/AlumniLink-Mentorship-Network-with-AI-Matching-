"""Migration for Feature 3: add mentor_type to mentors, year to alumni_applications."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text
from app.db.session import engine

with engine.connect() as conn:
    conn.execute(text(
        "ALTER TABLE mentors ADD COLUMN IF NOT EXISTS mentor_type VARCHAR NOT NULL DEFAULT 'alumni'"
    ))
    conn.execute(text(
        "ALTER TABLE alumni_applications ADD COLUMN IF NOT EXISTS year INTEGER"
    ))
    conn.commit()
    print("Migration complete.")

    r1 = conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name='mentors' AND column_name='mentor_type'"
    )).fetchone()
    r2 = conn.execute(text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name='alumni_applications' AND column_name='year'"
    )).fetchone()
    print("mentor_type column:", "OK" if r1 else "MISSING")
    print("year column:       ", "OK" if r2 else "MISSING")
