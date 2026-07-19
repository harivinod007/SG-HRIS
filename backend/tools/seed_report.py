"""Developer check: report seeded row counts per table.

Run with ``python -m tools.seed_report`` from the ``backend`` directory. Used as
verification evidence that the demonstration dataset is genuinely populated rather than
the application merely booting against an empty database.
"""

from sqlalchemy import func, select

from app.database import Base, SessionLocal


def main() -> int:
    """Print a row count for every table, and flag the empty ones.

    Returns:
        Process exit code: always 0. This is a report, not a gate.
    """
    import app.models  # noqa: F401  (registers every mapper)

    db = SessionLocal()
    try:
        empty: list[str] = []
        populated = 0
        for name, table in sorted(Base.metadata.tables.items()):
            count = db.scalar(select(func.count()).select_from(table)) or 0
            if count:
                populated += 1
                print(f"{name:36s} {count:6d}")
            else:
                empty.append(name)

        print("")
        print(f"POPULATED_TABLES={populated}")
        print(f"EMPTY_TABLES={len(empty)}")
        if empty:
            print("EMPTY: " + ", ".join(empty))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
