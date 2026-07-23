"""Load QueueRecords into PostGIS. CLI: python -m app.packs.uk.ingest.load_queue path.csv"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.queue import (
    NESO_COLUMNS,
    QueueRecord,
    normalise_site_name,
    parse_queue_rows,
)

_UPSERT = text(
    """
    INSERT INTO connection_queue
        (id, project_name, connection_site, connection_site_norm, capacity_mw,
         status, offer_date, reform_status, source, as_of)
    VALUES
        (:id, :project_name, :connection_site, :connection_site_norm, :capacity_mw,
         :status, :offer_date, :reform_status, :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        project_name = EXCLUDED.project_name,
        connection_site = EXCLUDED.connection_site,
        connection_site_norm = EXCLUDED.connection_site_norm,
        capacity_mw = EXCLUDED.capacity_mw,
        status = EXCLUDED.status,
        offer_date = EXCLUDED.offer_date,
        reform_status = EXCLUDED.reform_status,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[QueueRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "project_name": r.project_name,
                    "connection_site": r.connection_site,
                    "connection_site_norm": normalise_site_name(r.connection_site),
                    "capacity_mw": r.capacity_mw, "status": r.status,
                    "offer_date": r.offer_date, "reform_status": r.reform_status,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


def main(argv: list[str]) -> int:
    csv_path = Path(argv[0])
    with csv_path.open(encoding="utf-8-sig") as f:
        result = parse_queue_rows(csv.DictReader(f), NESO_COLUMNS,
                                  sources.NESO_QUEUE.dataset, sources.NESO_QUEUE.retrieved)
    n = load_records(get_engine(), result.records)
    print(f"loaded {n} queue entries ({result.skipped} skipped) from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
