"""Load the parcel<->title-number mapping into PostGIS.

INSPIRE Index Polygons (HMLR_LAND) carry no title number, and CCOD/OCOD
carry no parcel/inspire id -- the two datasets are joined only via a
separate `parcel_titles` mapping table (see sources.HMLR_LAND.notes and the
Phase 2 plan's naming contract). HMLR does not publish this mapping openly;
until a licensed feed is wired up, `parcel_titles` rows come from a
manually-curated CSV (headers: inspire_id,title_number). THIS CLI IS THAT
SEAM: source is pinned to the literal string "manual-mapping" and as_of to
today's date at CLI invocation time, rather than a `sources.SourceRef` --
swap this loader's source/as_of constants for a real `SourceRef` once a
licensed title-mapping feed exists.

CLI: python -m app.packs.uk.ingest.load_parcel_titles path.csv
"""
from __future__ import annotations

import csv
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine

# Idempotency choice: ON CONFLICT (inspire_id, title_number) DO NOTHING.
# The mapping's columns are entirely the (inspire_id, title_number) primary
# key -- there is no other payload to refresh -- so a duplicate row is a
# true no-op, not an update.
_UPSERT = text(
    """
    INSERT INTO parcel_titles (inspire_id, title_number, source, as_of)
    VALUES (:inspire_id, :title_number, :source, :as_of)
    ON CONFLICT (inspire_id, title_number) DO NOTHING
    """
)


def load_rows(engine: Engine, rows: list[dict], source: str, as_of: date | None) -> int:
    """Insert `rows` into `parcel_titles`. Returns the count of rows
    *attempted* (non-blank inspire_id/title_number), not the count of rows
    newly inserted -- duplicates hit ON CONFLICT DO NOTHING and still count
    towards the return value, matching load_ownership.load_records'
    "attempted" semantics."""
    n = 0
    with engine.begin() as conn:
        for row in rows:
            inspire_id = (row.get("inspire_id") or "").strip()
            title_number = (row.get("title_number") or "").strip()
            if not inspire_id or not title_number:
                continue
            conn.execute(
                _UPSERT,
                {
                    "inspire_id": inspire_id, "title_number": title_number,
                    "source": source, "as_of": as_of,
                },
            )
            n += 1
    return n


def main(argv: list[str]) -> int:
    csv_path = Path(argv[0])
    with csv_path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    n = load_rows(get_engine(), rows, "manual-mapping", date.today())
    print(f"loaded {n} parcel_titles rows from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
