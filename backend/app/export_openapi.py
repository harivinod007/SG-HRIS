"""Export the application's OpenAPI document to ``docs/openapi.json``.

Run from the ``backend`` directory::

    python -m app.export_openapi

The document written here is the contract the frontend builds against. It is only
authoritative once every router is mounted (the API integration barrier) — an export taken
before then legitimately contains an almost-empty ``paths`` object.
"""

import json
import sys
from pathlib import Path


def export(destination: Path | None = None) -> Path:
    """Write the OpenAPI document and report what it contains.

    Args:
        destination: Where to write the document. Defaults to ``<repo>/docs/openapi.json``.

    Returns:
        The path written.
    """
    from app.main import app

    target = destination or (
        Path(__file__).resolve().parents[2] / "docs" / "openapi.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    document = app.openapi()
    target.write_text(json.dumps(document, indent=2), encoding="utf-8")

    paths = document.get("paths", {})
    operations = sum(
        1
        for methods in paths.values()
        for method in methods
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    )
    tags = sorted(
        {
            tag
            for methods in paths.values()
            for operation in methods.values()
            if isinstance(operation, dict)
            for tag in operation.get("tags", [])
        }
    )

    print(f"WROTE={target}")
    print(f"PATHS={len(paths)}")
    print(f"OPERATIONS={operations}")
    print(f"TAGS={len(tags)}: {', '.join(tags)}")
    return target


if __name__ == "__main__":
    try:
        export()
    except Exception as exc:  # pragma: no cover - surfaced to the operator
        print(f"EXPORT_FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
