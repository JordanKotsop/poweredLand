"""Load OwnershipRecords into PostGIS.
CLI: python -m app.packs.uk.ingest.load_ownership <ccod|ocod> path.csv
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.ccod import CCOD_COLUMNS, OwnershipRecord, parse_ccod_rows

_UPSERT = text(
    """
    INSERT INTO ownership_records
        (id, title_number, proprietor_name, proprietorship_category, company_reg_no,
         country_incorporated, dataset, source, as_of)
    VALUES
        (:id, :title_number, :proprietor_name, :proprietorship_category, :company_reg_no,
         :country_incorporated, :dataset, :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        title_number = EXCLUDED.title_number,
        proprietor_name = EXCLUDED.proprietor_name,
        proprietorship_category = EXCLUDED.proprietorship_category,
        company_reg_no = EXCLUDED.company_reg_no,
        country_incorporated = EXCLUDED.country_incorporated,
        dataset = EXCLUDED.dataset,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[OwnershipRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "title_number": r.title_number,
                    "proprietor_name": r.proprietor_name,
                    "proprietorship_category": r.proprietorship_category,
                    "company_reg_no": r.company_reg_no,
                    "country_incorporated": r.country_incorporated,
                    "dataset": r.dataset, "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


# Only CCOD has a pinned column map + fixture (Task 2/5). OCOD shares the
# same proprietor-group shape plus a 'Country Incorporated (n)' column per
# slot (see sources.OCOD_OWNERSHIP.notes), but pinning CCOD_COLUMNS for it
# would silently drop that column (OCOD's defining field) and produce
# plausible-but-wrong records -- so "ocod" is kept in the CLI arg contract
# but dispatches to NotImplementedError until a real OCOD fixture + column
# map exist (see resolve_dataset() below).
_DATASETS = {
    "ccod": (CCOD_COLUMNS, "ccod", sources.CCOD_OWNERSHIP),
}


def resolve_dataset(dataset_key: str):
    """Look up the (column map, dataset name, SourceRef) for a CLI dataset
    key. Raises loudly for 'ocod' rather than falling back to CCOD's column
    map, which would silently omit country_incorporated -- OCOD's defining
    field -- and produce plausible-but-wrong ownership records."""
    if dataset_key == "ocod":
        raise NotImplementedError(
            "OCOD column map not yet pinned — needs an OCOD fixture; "
            "see sources.OCOD_OWNERSHIP.notes"
        )
    return _DATASETS[dataset_key]


def main(argv: list[str]) -> int:
    dataset_key, path = argv[0].lower(), Path(argv[1])
    cmap, dataset, ref = resolve_dataset(dataset_key)
    with path.open(encoding="utf-8-sig") as f:
        result = parse_ccod_rows(csv.DictReader(f), cmap, dataset, ref.dataset, ref.retrieved)
    n = load_records(get_engine(), result.records)
    print(f"loaded {n} ownership records ({result.skipped} skipped) from {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
