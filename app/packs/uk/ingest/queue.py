"""Parse NESO connection-register CSVs into QueueRecords. Pure — no I/O."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

_GENERIC_SUFFIXES = re.compile(
    r"\b(SUBSTATION|S/S|GSP|BSP|\d+\s*KV)\b", flags=re.IGNORECASE
)


def normalise_site_name(name: str) -> str:
    cleaned = _GENERIC_SUFFIXES.sub(" ", name.upper())
    cleaned = re.sub(r"[^A-Z0-9 ]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


@dataclass(frozen=True)
class QueueColumnMap:
    id: str
    project_name: str
    connection_site: str
    capacity_mw: str
    status: str
    offer_date: str | None = None
    reform_status: str | None = None


@dataclass(frozen=True)
class QueueRecord:
    id: str
    project_name: str
    connection_site: str
    capacity_mw: float | None
    status: str | None
    offer_date: date | None
    reform_status: str | None
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParseResult:
    records: list[QueueRecord]
    skipped: int


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", str(raw))
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _date(raw: str | None) -> date | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_queue_rows(
    rows: Iterable[dict], cmap: QueueColumnMap, source: str, as_of: date | None
) -> ParseResult:
    records: list[QueueRecord] = []
    skipped = 0
    for i, row in enumerate(rows):
        project = (row.get(cmap.project_name) or "").strip()
        site = (row.get(cmap.connection_site) or "").strip()
        if not project and not site:
            skipped += 1
            continue
        raw_id = (row.get(cmap.id) or "").strip() or f"{project}-{site}-{i}"
        records.append(
            QueueRecord(
                id=f"neso:{re.sub(r'[^a-z0-9]+', '-', raw_id.lower()).strip('-')}",
                project_name=project,
                connection_site=site,
                capacity_mw=_num(row.get(cmap.capacity_mw)),
                status=(row.get(cmap.status) or "").strip() or None,
                offer_date=_date(row.get(cmap.offer_date)) if cmap.offer_date else None,
                reform_status=(row.get(cmap.reform_status) or "").strip() or None
                if cmap.reform_status else None,
                source=source,
                as_of=as_of,
            )
        )
    return ParseResult(records=records, skipped=skipped)


# Pinned from tests/fixtures/uk/neso_queue_sample.csv header (Task 6), read
# with encoding='utf-8-sig' (source has a leading UTF-8 BOM — see
# sources.NESO_QUEUE.notes). Fixture header:
#   ['Project Name', 'Customer Name', 'Connection Site', 'Stage', 'MW Connected',
#    'MW Increase / Decrease', 'Cumulative Total Capacity (MW)', 'MW Effective From',
#    'Project Status', 'Agreement Type', 'HOST TO', 'Plant Type', 'Project ID',
#    'Project Number', 'Gate']
#
# id -> 'Project Number' (e.g. "PRO-003804"): unique and non-blank across the
# fixture (unlike 'Stage'/'Gate' which are often blank); 'Project ID' is also
# unique but is an opaque Salesforce-style key, so the human-readable register
# reference is preferred. If a future NESO export leaves this blank, the
# parser's row-index fallback (`f"{project}-{site}-{i}"`) covers it.
# capacity_mw -> 'Cumulative Total Capacity (MW)' per the brief: prefer the
# cumulative/total capacity figure over the incremental 'MW Connected' /
# 'MW Increase / Decrease' fields (21/25 fixture rows differ between the two).
# offer_date -> 'MW Effective From' (closest available date field per
# sources.NESO_QUEUE.notes; NESO's TEC register has no separate "offer
# accepted" date column).
# reform_status -> 'Gate' (connections-reform gate number, e.g. "1"; blank for
# most fixture rows -> None, never a fabricated value).
NESO_COLUMNS = QueueColumnMap(
    id="Project Number",
    project_name="Project Name",
    connection_site="Connection Site",
    capacity_mw="Cumulative Total Capacity (MW)",
    status="Project Status",
    offer_date="MW Effective From",
    reform_status="Gate",
)
