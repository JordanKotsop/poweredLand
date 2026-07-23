"""Parse CCOD/OCOD ownership CSVs into OwnershipRecords. Pure — no I/O.

CCOD (UK companies) and OCOD (overseas companies) publish up to four
proprietors per title as parallel column groups, e.g. 'Proprietor Name (1)',
'Company Registration No. (1)', 'Proprietorship Category (1)' for slot 1,
then '(2)'..'(4)'. OCOD additionally carries a 'Country Incorporated (n)'
column per slot; CCOD does not (CCOD is UK-only companies), so
country_incorporated is always None for CCOD-sourced records. One
OwnershipRecord is emitted per (title, proprietor slot) with a non-blank
proprietor name.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable


@dataclass(frozen=True)
class CcodColumnMap:
    title_number: str
    proprietor_name_cols: tuple[str, ...]
    category_cols: tuple[str, ...]
    reg_no_cols: tuple[str, ...]
    country_cols: tuple[str, ...]


@dataclass(frozen=True)
class OwnershipRecord:
    id: str
    title_number: str
    proprietor_name: str
    proprietorship_category: str | None
    company_reg_no: str | None
    country_incorporated: str | None
    dataset: str
    source: str
    as_of: date | None


@dataclass(frozen=True)
class OwnershipParseResult:
    records: list[OwnershipRecord]
    skipped: int


def _clean(raw: str | None) -> str | None:
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def parse_ccod_rows(
    rows: Iterable[dict], cmap: CcodColumnMap, dataset: str, source: str, as_of: date | None
) -> OwnershipParseResult:
    records: list[OwnershipRecord] = []
    skipped = 0
    slots = list(
        zip(cmap.proprietor_name_cols, cmap.category_cols, cmap.reg_no_cols, cmap.country_cols)
    )
    for row in rows:
        title = _clean(row.get(cmap.title_number))
        if title is None:
            skipped += 1
            continue
        for slot_index, (name_col, cat_col, reg_col, country_col) in enumerate(slots, start=1):
            name = _clean(row.get(name_col))
            if name is None:
                continue
            records.append(
                OwnershipRecord(
                    id=f"{dataset}:{title}:{slot_index}",
                    title_number=title,
                    proprietor_name=name,
                    proprietorship_category=_clean(row.get(cat_col)),
                    company_reg_no=_clean(row.get(reg_col)),
                    country_incorporated=_clean(row.get(country_col)),
                    dataset=dataset,
                    source=source,
                    as_of=as_of,
                )
            )
    return OwnershipParseResult(records=records, skipped=skipped)


# Pinned from tests/fixtures/uk/ccod_sample.csv header (37 columns, Task 2),
# read with encoding='utf-8-sig' per convention (cheap insurance — this
# fixture is plain UTF-8, but real CCOD/OCOD downloads are not guaranteed
# to be). Fixture header (see sources.CCOD_OWNERSHIP.notes for full detail):
#   Title Number, Tenure, Property Address, District, County, Region,
#   Postcode, Multiple Address Indicator, Price Paid, then four repeated
#   proprietor groups each with Proprietor Name (n), Company Registration
#   No. (n), Proprietorship Category (n), Proprietor (n) Address (1/2/3) for
#   n in 1..4, then Date Proprietor Added, Additional Proprietor Indicator,
#   Change Indicator (COU only), Change Date (COU only).
# CCOD has no 'Country Incorporated (n)' column (OCOD-only) -- country_cols
# below point at columns that don't exist in the CCOD fixture, so _clean()
# always returns None for CCOD-sourced rows (row.get() on a missing key is
# None, same as a blank cell). OCOD callers should pass their own
# CcodColumnMap with real 'Country Incorporated (n)' column names.
CCOD_COLUMNS = CcodColumnMap(
    title_number="Title Number",
    proprietor_name_cols=(
        "Proprietor Name (1)", "Proprietor Name (2)",
        "Proprietor Name (3)", "Proprietor Name (4)",
    ),
    category_cols=(
        "Proprietorship Category (1)", "Proprietorship Category (2)",
        "Proprietorship Category (3)", "Proprietorship Category (4)",
    ),
    reg_no_cols=(
        "Company Registration No. (1)", "Company Registration No. (2)",
        "Company Registration No. (3)", "Company Registration No. (4)",
    ),
    country_cols=(
        "Country Incorporated (1)", "Country Incorporated (2)",
        "Country Incorporated (3)", "Country Incorporated (4)",
    ),
)
