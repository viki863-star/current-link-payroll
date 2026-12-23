"""Server credentials for the deploy helpers.

The values live in ``.env`` (git-ignored) — never hard-code them in source.
``ssh_run.py`` and ``deploy_helper.py`` both import from this module so there
is exactly one place that knows where to read them from, and one place to
audit.

Reads, in order: the environment, then ``.env`` next to this file.
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - python-dotenv is in requirements.txt
    load_dotenv = None

ENV_FILE = Path(__file__).resolve().with_name(".env")

if load_dotenv is not None:
    load_dotenv(ENV_FILE)


def _require(name: str) -> str:
    """Fetch a mandatory value, failing loudly instead of connecting as ''."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(
            f"Missing {name} in {ENV_FILE}.\n"
            "Add it there - deploy credentials must not live in source code."
        )
    return value


# Non-secret defaults are safe to keep inline; the password is not.
HOST = os.environ.get("SERVER_HOST", "").strip() or "207.180.245.64"
PORT = int(os.environ.get("SERVER_PORT", "").strip() or "22")
USER = os.environ.get("SERVER_USER", "").strip() or "root"
PASSWORD = _require("SERVER_ROOT_PASSWORD")
