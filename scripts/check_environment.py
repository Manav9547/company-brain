"""Day 1 check 1 of 4: is this environment able to run the smoke test?

Prints versions, verifies imports, and reports every required variable as
SET or MISSING. Makes no network call and no LLM call. Exits non-zero if
anything required is absent.
"""

from __future__ import annotations

import importlib
import importlib.metadata as md
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import SECRET_VARS, load_config, load_env, missing_required  # noqa: E402

# (import name, distribution name, required?)
PACKAGES = [
    ("graphrag_sdk", "graphrag-sdk", True),
    ("falkordb", "falkordb", True),
    ("dotenv", "python-dotenv", True),
    ("litellm", "litellm", True),
    ("pytest", "pytest", False),
]


def main() -> int:
    print("=" * 62)
    print("Company Brain - Day 1 check 1/4: environment")
    print("=" * 62)

    print(f"\nPython {sys.version.split()[0]}")
    print(f"Executable: {sys.executable}")

    print("\nPackages")
    failures: list[str] = []
    for import_name, dist_name, required in PACKAGES:
        try:
            version = md.version(dist_name)
        except md.PackageNotFoundError:
            version = "-"
        try:
            importlib.import_module(import_name)
            status = "OK"
        except Exception as exc:  # noqa: BLE001 - we want the reason verbatim
            status = f"FAIL ({type(exc).__name__}: {exc})"
            if required:
                failures.append(f"{dist_name}: {status}")
        tag = "" if required else "  (optional)"
        print(f"  {dist_name:<16} {version:<12} {status}{tag}")

    print("\nConfiguration")
    load_env()
    missing = missing_required()
    config = load_config(require=False)
    for name, value in config.redacted().items():
        marker = "MISSING" if name in missing else ""
        shown = value if name not in SECRET_VARS else value
        print(f"  {name:<22} {shown:<34} {marker}")

    print("\nResult")
    if missing:
        print(f"  FAIL - missing configuration: {', '.join(missing)}")
    if failures:
        for item in failures:
            print(f"  FAIL - {item}")
    if not missing and not failures:
        print("  PASS - environment is ready")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
