"""Report third-party imports that the requirements files do not declare.

Anything imported but not declared works on a developer's machine - where it
was installed by hand or pulled in by something else - and then blows up on a
fresh install. That is exactly how ``openpyxl`` (XLSX export) and ``pymupdf``
(the CI regression gate) bit us.

The check is scope-aware, because the two requirements files answer different
questions:

``app/``      must run from ``requirements.txt`` alone, since that is all the
              production image installs. An import that only appears in
              requirements-dev.txt is a runtime dependency hiding in the wrong
              file and would break the next rebuild.

``tests/``    and ``scripts/`` may rely on ``requirements-dev.txt``, which
              starts with ``-r requirements.txt`` and so covers both.

Run:  python scripts/tools/check_requirements.py
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Top-level modules that ship with Python itself.
STDLIB = set(
    """__future__ abc argparse ast asyncio base64 calendar collections concurrent
    contextlib copy csv ctypes dataclasses datetime decimal difflib email enum
    fnmatch fractions functools gc getpass glob gzip hashlib heapq hmac html http
    importlib inspect io itertools json logging math mimetypes multiprocessing os
    pathlib platform pprint queue re secrets shutil signal socket sqlite3 ssl
    string struct subprocess sys tempfile textwrap threading time timeit
    traceback types typing unittest urllib uuid warnings weakref xml zipfile
    zlib smtplib""".split()
)

# Our own top-level modules.
LOCAL = {
    "app", "tests", "serve", "deploy_credentials", "ssh_run", "deploy_helper",
    "conftest", "migrate_docs",
}

# Distribution names differ from import names in both spelling and casing:
# requirements.txt writes ``Werkzeug`` / ``pillow-heif`` while the imports are
# ``werkzeug`` / ``pillow_heif``. Everything is compared lower-cased.
IMPORT_TO_DIST = {
    # runtime
    "flask": "flask",
    "flask_wtf": "flask-wtf",
    "werkzeug": "werkzeug",          # Flask transitive, now declared directly
    "markupsafe": "markupsafe",      # Jinja2 transitive, now declared directly
    "click": "click",                # Flask transitive, now declared directly
    "dotenv": "python-dotenv",
    "reportlab": "reportlab",
    "pypdf": "pypdf",
    "arabic_reshaper": "arabic-reshaper",
    "bidi": "python-bidi",
    "psycopg": "psycopg",
    "PIL": "pillow",
    "openpyxl": "openpyxl",
    "waitress": "waitress",
    "google": "google-genai",
    "pdf2image": "pdf2image",
    "pillow_heif": "pillow-heif",    # import pillow_heif, pip pillow-heif
    "pytesseract": "pytesseract",
    # dev only
    "pytest": "pytest",
    "ruff": "ruff",
    "paramiko": "paramiko",
    "pymupdf": "pymupdf",
    "fitz": "pymupdf",
    "pptx": "python-pptx",           # import pptx, pip python-pptx
    "PyPDF2": "pypdf",               # deprecated; scripts migrated off it
}


def imports_in(path: Path) -> set[str]:
    """Top-level module names imported anywhere in *path*.

    Relative imports (``from . import x``) are skipped - they resolve inside
    our own package - and a file that does not parse returns nothing rather
    than aborting the whole scan.
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    return found


def declared_in(filename: str) -> set[str]:
    """Lower-cased distribution names declared in one requirements file."""
    path = REPO / filename
    if not path.exists():
        return set()
    names: set[str] = set()
    for req in path.read_text(encoding="utf-8").splitlines():
        line = req.split("#", 1)[0].strip()
        if not line or line.startswith("-"):   # skips comments and -r includes
            continue
        names.add(re.split(r"[<>=!~\[; ]", line, maxsplit=1)[0].lower())
    return names


def main() -> int:
    runtime = declared_in("requirements.txt")
    # requirements-dev.txt begins with `-r requirements.txt`, so unioning the
    # two files reproduces exactly what a `pip install -r requirements-dev.txt`
    # gives a developer or a CI runner.
    dev = runtime | declared_in("requirements-dev.txt")
    print(f"  declared: {len(runtime)} runtime, {len(dev)} incl. requirements-dev.txt")

    used: dict[str, list[str]] = {}
    for folder in ("app", "tests", "scripts"):
        root = REPO / folder
        if not root.exists():
            continue
        for py in root.rglob("*.py"):
            for mod in imports_in(py):
                if mod in STDLIB or mod in LOCAL:
                    continue
                used.setdefault(mod, []).append(str(py.relative_to(REPO)))

    missing: dict[str, tuple[str, list[str], bool, str]] = {}
    for mod, where in sorted(used.items()):
        dist = IMPORT_TO_DIST.get(mod, mod).lower()
        # If app/ imports it, the production image needs it on its own.
        needs_runtime = any(w.startswith("app/") for w in where)
        pool = runtime if needs_runtime else dev
        if dist in pool or mod.lower() in pool:
            continue
        scope = "requirements.txt" if needs_runtime else "requirements-dev.txt"
        # Installed-but-undeclared is the dangerous case: it works today on
        # this machine and fails on the next fresh install.
        installed = importlib.util.find_spec(mod) is not None
        missing[mod] = (dist, sorted(set(where)), installed, scope)

    if not missing:
        print("\n  OK - every third-party import is declared where it is needed.")
        return 0

    print(f"\n  {len(missing)} import(s) NOT declared where they are needed:\n")
    for mod, (dist, where, installed, scope) in missing.items():
        state = "installed locally (works by accident)" if installed else "NOT installed"
        print(f"    {mod:<16} -> pip package '{dist}'")
        print(f"        needs: {scope}   [{state}]")
        for w in where[:4]:
            print(f"        imported by: {w}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
