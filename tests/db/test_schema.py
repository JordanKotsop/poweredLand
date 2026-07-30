import pytest
from sqlalchemy import text


@pytest.mark.db
@pytest.mark.parametrize(
    "table",
    [
        "grid_nodes", "connection_queue", "parcels", "ownership_records",
        "parcel_titles", "generation_assets",
    ],
)
def test_required_tables_exist(db_engine, table):
    with db_engine.connect() as conn:
        ok = conn.execute(
            text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}
        ).scalar()
        assert ok, f"table {table} missing — run: alembic upgrade head"
