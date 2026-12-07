"""Every backend test runs against a scratch copy of the workspace, never the real one."""
import hashlib
import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REAL_WS = Path(os.environ.get("PB_REAL_WORKSPACE", ROOT / "workspace" / "Podcast_Brain_Workspace"))


def tree_hashes(root: Path) -> dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


@pytest.fixture(scope="session")
def scratch_ws(tmp_path_factory) -> Path:
    dst = tmp_path_factory.mktemp("ws") / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, dst, ignore=shutil.ignore_patterns("__pycache__"))
    return dst


@pytest.fixture(scope="session")
def client(scratch_ws):
    os.environ["PB_WORKSPACE"] = str(scratch_ws)
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)
