"""UK connection-queue layer: deterministic site-name matching only.
LLM-assisted entity matching arrives with Phase 2's resolve module."""
from __future__ import annotations

from sqlalchemy import Engine, text

from app.core.models import Confidence, ConnectionQueueEntry, GridNode, Sourced
from app.packs.uk.ingest.queue import normalise_site_name

_QUERY = text(
    """
    SELECT id, project_name, connection_site, capacity_mw, status,
           offer_date, reform_status, source, as_of
    FROM connection_queue
    WHERE connection_site_norm <> ''
      AND (connection_site_norm LIKE '%' || :name || '%'
       OR :name LIKE '%' || connection_site_norm || '%')
    """
)


def _sourced(value, row, unit=None, confidence=Confidence.MEDIUM):
    if value is None:
        return Sourced.absent(row["source"])
    return Sourced(value=value, source=row["source"], confidence=confidence,
                   unit=unit, as_of=row["as_of"])


def entries_for_node(engine: Engine, node: GridNode) -> list[ConnectionQueueEntry]:
    name = normalise_site_name(node.name)
    if not name:
        return []
    with engine.connect() as conn:
        rows = conn.execute(_QUERY, {"name": name}).mappings().all()
    return [
        ConnectionQueueEntry(
            id=row["id"],
            project_name=_sourced(row["project_name"], row),
            connection_site=_sourced(row["connection_site"], row),
            capacity_mw=_sourced(row["capacity_mw"], row, unit="MW"),
            status=_sourced(row["status"], row),
            offer_date=_sourced(row["offer_date"], row),
            reform_status=_sourced(row["reform_status"], row),
        )
        for row in rows
    ]
