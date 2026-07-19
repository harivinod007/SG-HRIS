"""Developer check: prove the model layer creates cleanly and uses no Float columns.

Run with ``python -m tools.verify_models`` from the ``backend`` directory.
"""

from sqlalchemy import Float

from app.database import Base, engine


def main() -> int:
    """Create every table and assert no monetary column uses Float.

    Returns:
        Process exit code: 0 when clean, 1 when a Float column is present.
    """
    import app.models  # noqa: F401  (registers every mapper)

    Base.metadata.create_all(engine)
    tables = sorted(Base.metadata.tables)
    print("TABLES=" + str(len(tables)))
    print(", ".join(tables))

    float_columns = [
        table.name + "." + column.name
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, Float)
    ]
    print("FLOAT_COLUMNS=" + (", ".join(float_columns) if float_columns else "NONE"))
    return 1 if float_columns else 0


if __name__ == "__main__":
    raise SystemExit(main())
