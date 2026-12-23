"""Report route handlers that are reachable without any authentication.

Auth in this app happens three different ways, so a decorator-only scan is
useless:

1. per-route decorators   ``@_login_required("admin")``
2. blueprint guards       ``@supplier_bp.before_request`` in ``__init__.py``
3. inline session checks  ``if not session.get("technician_code"): redirect``

This script recognises all three and only lists routes with none of them.
Run:  python scripts/tools/find_unauthenticated_routes.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

ROUTE_DECOS = {"route", "get", "post", "put", "delete", "patch"}
AUTH_DECORATORS = ("_login_required", "login_required", "admin_required", "before_request")

# Names that mean "this route decided who you are" when called in the body.
AUTH_CALLS = (
    "_current_role",
    "_current_driver_id",
    "_current_supplier_party_code",
    "_current_admin_workspace",
    "require_role",
    "session.get",
)

# Endpoints that are public by design (marketing site, login forms, token
# links). Listed explicitly so anything else that shows up is a real finding.
PUBLIC_BY_DESIGN = {
    "home", "brochure", "company_profile", "services", "contact_submit",
    "company_logo", "login", "logout", "accounts_login",
    "supplier_register", "supplier_activate", "supplier_login",
    "supplier_forgot_password", "supplier_quotations",
    "technician_login", "technician_direct_login",
    "reset_password", "forgot_password",
}


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    return ""


def blueprint_guards() -> dict[str, str]:
    """Map blueprint variable name -> guard description, from each __init__.py."""
    guards: dict[str, str] = {}
    for init in (REPO / "app").rglob("__init__.py"):
        try:
            tree = ast.parse(init.read_text(encoding="utf-8"), filename=str(init))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decos = [_dotted(d) for d in node.decorator_list]
            if any(AUTH_DECORATORS[-1] in d for d in decos):
                # find the blueprint name this hook belongs to
                for deco in decos:
                    if deco.endswith(".before_request"):
                        guards[deco.split(".")[0]] = f"{init.relative_to(REPO)}:{node.lineno}"
    return guards


def scan(path: Path, guarded_blueprints: dict[str, str]) -> list[dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    open_routes: list[dict] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decos = [_dotted(d) for d in node.decorator_list]
        methods: list[str] = []
        is_route = False
        # The blueprint is identified by the route decorator's own prefix:
        # ``@supplier_bp.route(...)`` -> ``supplier_bp``. Deriving it from the
        # ``Blueprint(...)`` assignment fails because the routes modules import
        # the blueprint instead of creating it.
        prefixes: set[str] = set()
        for d, original in zip(decos, node.decorator_list):
            tail = d.rsplit(".", 1)[-1].lower()
            if tail in ROUTE_DECOS:
                is_route = True
                prefixes.add(d.rsplit(".", 1)[0])
                if isinstance(original, ast.Call) and original.args:
                    arg0 = original.args[0]
                    if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                        methods.append(arg0.value)
        if not is_route:
            continue
        if any(any(tok in d for tok in AUTH_DECORATORS) for d in decos):
            continue
        # A blueprint-level before_request guard counts as protection for
        # every route mounted on that blueprint.
        if prefixes & set(guarded_blueprints):
            continue
        # inline session / role check counts as protection
        body_auth = any(
            isinstance(n, ast.Call) and any(c in _dotted(n.func) for c in AUTH_CALLS)
            for n in ast.walk(node)
        )
        if body_auth:
            continue

        open_routes.append(
            {
                "line": node.lineno,
                "name": node.name,
                "methods": sorted(set(methods)) or ["<helper>"],
                "blueprint": ",".join(sorted(prefixes)) or "-",
            }
        )
    return open_routes


def main() -> int:
    guards = blueprint_guards()
    print("Blueprint-level auth guards found:")
    for bp, where in sorted(guards.items()):
        print(f"  {bp:<14} {where}")
    if not guards:
        print("  (none)")

    targets = [
        REPO / "app" / "routes.py",
        *sorted((REPO / "app").glob("*/routes.py")),
    ]
    total = 0
    print("\nRoutes with NO auth (decorator, blueprint guard, or inline check):")
    for path in targets:
        if not path.exists():
            continue
        findings = scan(path, guards)
        if not findings:
            continue
        rel = path.relative_to(REPO)
        print(f"\n  {rel}")
        for f in sorted(findings, key=lambda x: x["line"]):
            flag = "  <-- public by design" if f["name"] in PUBLIC_BY_DESIGN else ""
            print(f"    {f['line']:>6}  {','.join(f['methods']):<12} {f['name']}{flag}")
            total += 1

    print(f"\nTOTAL needing review: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
