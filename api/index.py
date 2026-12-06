from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Vercel mounts the source read-only. The legacy application creates its upload
# directory at import time, so redirect that one mkdir to ephemeral storage.
_original_mkdir = Path.mkdir

def _serverless_safe_mkdir(path: Path, *args, **kwargs):
    if os.environ.get("VERCEL") and path == ROOT / "uploads":
        return _original_mkdir(Path("/tmp/thunder-clap-uploads"), parents=True, exist_ok=True)
    return _original_mkdir(path, *args, **kwargs)

Path.mkdir = _serverless_safe_mkdir
sys.path.insert(0, str(ROOT))
os.environ.setdefault("THUNDER_CLAP_COOKIE_SECURE", "1")

from main import app  # noqa: E402
import main as application  # noqa: E402

# Never attempt writes in the immutable deployment package.
if os.environ.get("VERCEL"):
    application.UPLOAD_DIR = Path("/tmp/thunder-clap-uploads")
    application.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@app.get("/health")
def health():
    from database import database_healthcheck
    database_healthcheck()
    return {"status": "ok", "database": "postgres" if os.environ.get("DATABASE_URL") else "sqlite"}
