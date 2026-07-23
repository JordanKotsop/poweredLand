import pytest
from sqlalchemy import text


@pytest.mark.db
def test_grid_and_queue_tables_exist(db_engine):
    with db_engine.connect() as conn:
        for table in ("grid_nodes", "connection_queue"):
            ok = conn.execute(
                text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}
            ).scalar()
            assert ok, f"table {table} missing — run: alembic upgrade head"
