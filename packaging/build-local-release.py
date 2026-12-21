"""Build a ZIP from the production *local* frontend and tracked backend sources."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "frontend/dist"
OUTPUT = Path(sys.argv[1]).resolve()
IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".venv", ".env", "data", "local-data", "logs", "node_modules", "*.pyc")
if not (DIST / "index.html").is_file():
    raise SystemExit("Build the local frontend first.")
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp) / "IRIS"
    folder.mkdir()
    shutil.copytree(ROOT / "backend", folder / "backend", ignore=IGNORE)
    shutil.copytree(DIST, folder / "frontend/dist", ignore=shutil.ignore_patterns("install", "downloads"))
    for name in ("README.md", "API_CONTRACT.md", "API_CONTRACT_EXTENSIONS.md"):
        shutil.copy2(ROOT / name, folder / name)
    for name in ("launch.py", "Start-IRIS.cmd", "START-HERE.txt"):
        shutil.copy2(ROOT / "packaging" / name, folder / name)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(folder.parent))
with zipfile.ZipFile(OUTPUT) as archive:
    assert archive.testzip() is None
    names = set(archive.namelist())
    assert {"IRIS/Start-IRIS.cmd", "IRIS/launch.py", "IRIS/backend/main.py", "IRIS/frontend/dist/index.html"}.issubset(names)
    assert not any(set(Path(n).parts) & {".env", "data", "local-data", ".venv", "node_modules", "__pycache__"} for n in names)
digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
OUTPUT.with_suffix(".zip.sha256").write_text(f"{digest}  {OUTPUT.name}\n")
print(f"Built {OUTPUT.name} ({OUTPUT.stat().st_size} bytes), SHA-256 {digest}")
