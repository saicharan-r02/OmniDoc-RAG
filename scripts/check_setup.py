"""
Check that this machine is ready to run OmniDoc-RAG, and say exactly how to fix anything that is not.

    python scripts/check_setup.py

It only reads things. Secrets are never printed (it says "set" or "missing").
Exit code 0 means ready, 1 means something needs fixing.
"""
import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
OK, WARN, FAIL = "OK     ", "WARN   ", "MISSING"

REQUIRED_PACKAGES = [
    ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("pydantic", "pydantic"), ("dotenv", "python-dotenv"),
    ("requests", "requests"), ("yaml", "pyyaml"), ("numpy", "numpy"),
    ("chromadb", "chromadb"), ("sentence_transformers", "sentence-transformers"), ("torch", "torch"),
]


def parse_env(path: Path) -> Dict[str, str]:
    """Tiny .env reader (KEY=VALUE lines, # comments, optional quotes)."""
    values: Dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def check_python() -> Tuple[str, str, str]:
    v = sys.version_info
    if v < (3, 10):
        return FAIL, f"Python {v.major}.{v.minor}", "Install Python 3.10 or newer (3.11 or 3.12 is the safest choice)."
    return OK, f"Python {v.major}.{v.minor}.{v.micro}", ""


def check_packages(need_postgres: bool) -> List[Tuple[str, str, str]]:
    rows = []
    wanted = list(REQUIRED_PACKAGES)
    if need_postgres:
        wanted.append(("psycopg_pool", "psycopg[binary,pool]"))
    for module, pip_name in wanted:
        try:
            importlib.import_module(module)
            rows.append((OK, f"package {pip_name}", ""))
        except Exception as exc:  # ImportError, or a broken binary install
            rows.append((FAIL, f"package {pip_name}", f"Run: pip install -r requirements.txt   ({exc.__class__.__name__})"))
    return rows


def check_key(env: Dict[str, str]) -> Tuple[str, str, str]:
    key = os.environ.get("NVIDIA_API_KEY", "") or env.get("NVIDIA_API_KEY", "")
    if not key or "your-key-here" in key:
        return FAIL, "NVIDIA_API_KEY", "Add a line  NVIDIA_API_KEY=nvapi-...  to the .env file (create it from .env.example)."
    if not key.startswith("nvapi-"):
        return WARN, "NVIDIA_API_KEY is set", "It does not start with nvapi-. Check you copied the whole key."
    return OK, "NVIDIA_API_KEY is set", ""


def check_data(env: Dict[str, str], root: Path = ROOT) -> Tuple[str, str, str]:
    if os.environ.get("DATABASE_URL") or env.get("DATABASE_URL"):
        return OK, "notes database: Postgres (DATABASE_URL is set)", "Run scripts/migrate_chroma_to_pgvector.py once if the table is empty."
    sqlite = root / "pdf_db" / "chromadb" / "chroma.sqlite3"
    if sqlite.exists() and sqlite.stat().st_size > 0:
        return OK, "notes database: local pdf_db/chromadb folder", ""
    for name in ("PDF_db.zip", "pdf_db.zip", "PDF_DB.zip"):
        if (root / name).exists():
            return OK, f"notes database: {name} found, it is unpacked on the first start", ""
    if os.environ.get("VECTOR_DB_URL") or env.get("VECTOR_DB_URL"):
        return OK, "notes database: downloaded from VECTOR_DB_URL on the first start", ""
    return FAIL, "notes database", ("Copy your pdf_db folder (so that pdf_db/chromadb/chroma.sqlite3 exists) or PDF_db.zip into the "
                                     "project root, or set DATABASE_URL. Without notes every question says it cannot find anything.")


def check_frontend(root: Path = ROOT) -> List[Tuple[str, str, str]]:
    rows = []
    node, npm = shutil.which("node"), shutil.which("npm")
    if node:
        try:
            version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
            major = int(version.lstrip("v").split(".")[0])
            rows.append((OK if major >= 18 else FAIL, f"Node.js {version}", "" if major >= 18 else "Install Node.js 20 LTS or newer from nodejs.org."))
        except Exception:
            rows.append((WARN, "Node.js found but its version could not be read", ""))
    else:
        built = (root / "frontend" / "dist" / "index.html").exists()
        rows.append((WARN if built else FAIL, "Node.js", "" if built else "Install Node.js 20 LTS from nodejs.org (needed once to build the interface)."))
    if not npm and node:
        rows.append((FAIL, "npm", "npm normally installs with Node.js. Reinstall Node.js."))
    if (root / "frontend" / "dist" / "index.html").exists():
        rows.append((OK, "interface built (frontend/dist)", ""))
    else:
        rows.append((FAIL, "interface not built yet", "Run:  cd frontend  then  npm install  then  npm run build  and come back."))
    return rows


def main() -> int:
    env = parse_env(ROOT / ".env")
    rows: List[Tuple[str, str, str]] = []
    rows.append(check_python())
    need_pg = bool(os.environ.get("DATABASE_URL") or env.get("DATABASE_URL"))
    rows.extend(check_packages(need_pg))
    rows.append((OK if (ROOT / ".env").exists() else WARN, ".env file", "" if (ROOT / ".env").exists() else "Copy .env.example to .env and fill it in."))
    rows.append(check_key(env))
    rows.append(check_data(env))
    rows.extend(check_frontend())

    print(f"\nOmniDoc-RAG setup check  ({ROOT})\n")
    for status, name, hint in rows:
        print(f"  [{status}] {name}")
        if hint:
            print(f"            -> {hint}")
    problems = [r for r in rows if r[0] == FAIL]
    print()
    if problems:
        print(f"{len(problems)} thing(s) to fix. Fix them, then run this check again.")
        return 1
    print("Everything is in place. Start the app with:  python api.py   then open  http://localhost:10000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
