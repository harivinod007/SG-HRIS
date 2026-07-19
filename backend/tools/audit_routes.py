"""Audit every mounted route for an explicit role guard.

This is the enforcement point for the highest-severity risk in an HRIS: a route without a
role guard leaks salary and NRIC-class personal data across the whole staff roster.

The audit walks the LIVE application's routes, so a newly added route is covered
automatically — there is no inventory to keep in sync and therefore nothing to forget.

Run with ``python -m tools.audit_routes`` from the ``backend`` directory. Writes
``docs/ROUTE_GUARD_AUDIT.md`` and exits non-zero if any route is unguarded or any path is
declared twice.
"""

import sys
from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute

#: Routes that are deliberately public. Everything else MUST carry a role guard.
PUBLIC_PATHS = {
    "/api/health",
    "/api/auth/login",
    "/api/auth/demo-info",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/docs/oauth2-redirect",
}

#: Dependency callables that establish identity but do not by themselves restrict a role.
IDENTITY_ONLY = {"get_current_user", "get_current_active_employee"}


def guard_allowed_roles(route: APIRoute) -> set[str]:
    """Return the exact set of role names a route admits.

    ``require_roles`` closes over an ``allowed`` set, so the admitted roles can be read
    back off the closure. This is far more useful than the guard's *name*: it lets a test
    assert "an EMPLOYEE must be refused here" directly from the implementation, rather
    than from a hand-maintained list that can silently drift.

    Args:
        route: The mounted route to inspect.

    Returns:
        The union of role names admitted by the route's guards. An empty set means either
        no role guard, or a guard that admits nobody.
    """
    allowed: set[str] = set()

    def visit(dependant: Any, depth: int = 0) -> None:
        if depth > 6:
            return
        call = getattr(dependant, "call", None)
        closure = getattr(call, "__closure__", None)
        if call is not None and getattr(call, "__name__", "") == "_guard" and closure:
            for cell in closure:
                try:
                    contents = cell.cell_contents
                except ValueError:  # pragma: no cover - empty cell
                    continue
                if isinstance(contents, set) and all(
                    isinstance(item, str) for item in contents
                ):
                    allowed.update(contents)
        for sub in getattr(dependant, "dependencies", []) or []:
            visit(sub, depth + 1)

    visit(route.dependant)
    return allowed


def _guard_names(route: APIRoute) -> tuple[list[str], list[str]]:
    """Extract the guard and identity dependencies attached to a route.

    Walks the route's flattened dependency graph, which catches guards applied three ways:
    as a ``dependencies=[Depends(...)]`` argument, as an annotated parameter such as
    ``actor: HrUser``, and as a nested dependency of either.

    Args:
        route: The mounted route to inspect.

    Returns:
        A tuple of (role-guard names, identity-only dependency names).
    """
    guards: list[str] = []
    identity: list[str] = []

    def visit(dependant: Any, depth: int = 0) -> None:
        if depth > 6:
            return
        call = getattr(dependant, "call", None)
        if call is not None:
            name = getattr(call, "__name__", "")
            qualname = getattr(call, "__qualname__", "")
            # require_roles() returns a closure named `_guard`; its qualname carries the
            # factory name, which is how a role guard is distinguished from any other
            # dependency.
            if name == "_guard" or "require_roles" in qualname:
                guards.append(qualname.split(".")[0] or name)
            elif name in IDENTITY_ONLY:
                identity.append(name)
        for sub in getattr(dependant, "dependencies", []) or []:
            visit(sub, depth + 1)

    visit(route.dependant)
    return guards, identity


def collect_api_routes(
    routes: Any, prefix: str = "", depth: int = 0
) -> list[tuple[str, APIRoute]]:
    """Recursively collect every APIRoute reachable from a route collection.

    FastAPI 0.139 wraps an included router in a private ``_IncludedRouter`` entry holding
    ``original_router`` and ``include_context``, rather than flattening the router's routes
    into ``app.routes``. Walking only the top level therefore finds just the directly
    declared routes — which would make this audit report a clean bill of health while
    auditing almost nothing. Both shapes are handled so the audit stays honest across
    FastAPI versions.

    Args:
        routes: A route collection to walk.
        prefix: Path prefix accumulated from enclosing routers.
        depth: Current recursion depth, bounded as a cycle guard.

    Returns:
        (full path, route) pairs, in declaration order.
    """
    found: list[tuple[str, APIRoute]] = []
    if depth > 6:
        return found

    for route in routes:
        if isinstance(route, APIRoute):
            found.append((prefix + route.path, route))
            continue

        # FastAPI >= 0.136 include wrapper.
        original = getattr(route, "original_router", None)
        if original is not None:
            context = getattr(route, "include_context", None)
            nested_prefix = prefix + (getattr(context, "prefix", "") or "")
            found.extend(
                collect_api_routes(getattr(original, "routes", []), nested_prefix, depth + 1)
            )
            continue

        # Older FastAPI / plain sub-router shape.
        nested = getattr(route, "routes", None)
        if nested:
            found.extend(
                collect_api_routes(nested, prefix + getattr(route, "prefix", ""), depth + 1)
            )

    return found


def main() -> int:
    """Audit all routes, write the report, and gate on any unguarded route.

    Returns:
        Process exit code: 0 when every non-public route is guarded and no path is
        duplicated, 1 otherwise.
    """
    from app.main import app

    rows: list[tuple[str, str, str, str]] = []
    unguarded: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    duplicates: list[str] = []

    api_routes = collect_api_routes(app.routes)
    if len(api_routes) < 50:
        print(
            f"REFUSING TO PASS: only {len(api_routes)} routes discovered, which is far "
            "fewer than this application declares. The audit is not seeing the real route "
            "table.",
            file=sys.stderr,
        )
        return 1

    for path, route in api_routes:
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            key = (method, path)
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                duplicates.append(f"{method} {path}")

            tag = (route.tags[0] if route.tags else "—")
            if path in PUBLIC_PATHS:
                rows.append((method, path, tag, "PUBLIC (intentional)"))
                continue

            guards, identity = _guard_names(route)
            if guards:
                verdict = ", ".join(sorted(set(guards)))
            elif identity:
                # Authenticated but role-unrestricted. Legitimate for self-service reads
                # that scope to the caller internally; recorded explicitly so it is a
                # visible decision rather than an oversight.
                verdict = "AUTHENTICATED (any role; caller-scoped)"
            else:
                verdict = "*** NO GUARD ***"
                unguarded.append(f"{method} {path}")
            rows.append((method, path, tag, verdict))

    rows.sort(key=lambda row: (row[2], row[1], row[0]))

    target = Path(__file__).resolve().parents[2] / "docs" / "ROUTE_GUARD_AUDIT.md"
    target.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Route guard audit",
        "",
        "Generated by `python -m tools.audit_routes` from the **live application's** route",
        "table, so a newly added route appears here automatically and an unguarded one fails",
        "the audit rather than shipping quietly.",
        "",
        "Frozen rule (docs/CONTRACT.md §3): every endpoint declares an explicit role guard.",
        "`require_roles()` denies by default — with no roles it rejects every caller, so an",
        "accidentally-empty role list fails closed rather than open.",
        "",
        f"- Routes audited: **{len(rows)}**",
        f"- Unguarded routes: **{len(unguarded)}**",
        f"- Duplicate paths: **{len(duplicates)}**",
        "",
        "| Method | Path | Module | Guard |",
        "|---|---|---|---|",
    ]
    lines += [f"| `{m}` | `{p}` | {t} | {g} |" for m, p, t, g in rows]

    if unguarded:
        lines += ["", "## Unguarded routes — MUST be fixed", ""]
        lines += [f"- `{item}`" for item in unguarded]
    if duplicates:
        lines += ["", "## Duplicate paths", ""]
        lines += [f"- `{item}`" for item in duplicates]

    target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"ROUTES_AUDITED={len(rows)}")
    print(f"UNGUARDED={len(unguarded)}")
    print(f"DUPLICATES={len(duplicates)}")
    print(f"REPORT={target}")
    if unguarded:
        print("UNGUARDED_ROUTES: " + "; ".join(unguarded), file=sys.stderr)
    if duplicates:
        print("DUPLICATE_ROUTES: " + "; ".join(duplicates), file=sys.stderr)

    return 1 if (unguarded or duplicates) else 0


if __name__ == "__main__":
    raise SystemExit(main())
