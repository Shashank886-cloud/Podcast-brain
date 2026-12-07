"""Where the workspace lives. The workspace folder is the database."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def workspace_root() -> Path:
    """Folder that holds `Podcast Brain/`, `toolkit/` and `operator/`."""
    env = os.environ.get("PB_WORKSPACE")
    if env:
        return Path(env).resolve()
    return ROOT / "workspace" / "Podcast_Brain_Workspace"


def library(ws: Path | None = None) -> Path:
    return (ws or workspace_root()) / "Podcast Brain"


def episodes_dir(ws: Path | None = None) -> Path:
    return library(ws) / "Episode Workspaces"
