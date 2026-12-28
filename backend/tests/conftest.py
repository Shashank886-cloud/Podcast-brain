"""Every backend test runs against a scratch copy of the workspace, never the real one."""
import hashlib
import os
import shutil
import tempfile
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


# With no PB_WORKSPACE the app uses the real workspace. A test's own setting ends with the test, but a background thread it
# started may not: on 2026-12-28 one saved a fake "clip 9.mov" into Shashank's Clips Inbox. So the fallback is an empty folder.
_NOWHERE = Path(tempfile.mkdtemp(prefix="pb-tests-"))
os.environ["PB_WORKSPACE"] = str(_NOWHERE / "Podcast_Brain_Workspace")
os.environ["PB_DOWNLOAD_STAGING"] = str(_NOWHERE / "staging")


os.environ.setdefault("PB_ROMANIZE", "builtin")   # captions: no Claude call in tests (app/romanize.py)


BIG = 20 * 1024 * 1024


def _copy(src, dst):
    """Episode videos are linked, not copied: each test run copied the whole workspace (2 GB+ with the videos) and the
    leftover runs filled Shashank's disk on 2026-12-11. Tests never write to a video; the real-workspace hash check
    would catch it if one did."""
    if os.path.getsize(src) > BIG:
        try:
            os.link(src, dst)
            return dst
        except OSError:
            pass
    return shutil.copy2(src, dst)


@pytest.fixture(scope="session")
def scratch_ws(tmp_path_factory) -> Path:
    dst = tmp_path_factory.mktemp("ws") / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, dst, ignore=shutil.ignore_patterns("__pycache__"), copy_function=_copy)
    # The console's own run records and settings stay out of tests too: loading the real runs folder
    # in a second process marks a run that the open console is still doing as interrupted.
    os.environ.setdefault("PB_RUNS_DIR", str(dst.parent / "runs"))
    os.environ.setdefault("PB_SETTINGS", str(dst.parent / "settings.json"))
    return dst


@pytest.fixture(scope="session")
def client(scratch_ws):
    os.environ["PB_WORKSPACE"] = str(scratch_ws)
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)
