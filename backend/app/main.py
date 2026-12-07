"""Podcast Brain Operator Console: thin FastAPI layer over the workspace and toolkit.

Milestone 1 is read-only. No route here writes to the workspace.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import derive, store
from .config import ROOT, workspace_root

app = FastAPI(title="Podcast Brain Operator Console", docs_url="/api/docs", openapi_url="/api/openapi.json")


def _ep(ep: str) -> str:
    try:
        store.episode_dir(ep)
    except KeyError:
        raise HTTPException(404, f"No episode workspace called {ep}.")
    return ep


@app.get("/api/health")
def health():
    ws = workspace_root()
    return {"ok": ws.is_dir(), "workspace": str(ws)}


@app.get("/api/episodes")
def episodes():
    return [derive.episode_summary(ep) for ep in store.episode_ids()]


@app.get("/api/episodes/{ep}")
def episode(ep: str):
    return derive.episode_summary(_ep(ep))


@app.get("/api/episodes/{ep}/eid")
def eid(ep: str):
    return store.load_eid(_ep(ep))


@app.get("/api/episodes/{ep}/pipeline")
def pipeline(ep: str):
    return derive.pipeline(_ep(ep))


@app.get("/api/episodes/{ep}/validation")
def validation(ep: str):
    return derive.validation(_ep(ep))


@app.post("/api/episodes/{ep}/validation/run")
def validation_run(ep: str):
    """Re-runs the validator on the current EID. Writes only to a temporary folder."""
    return derive.validation(_ep(ep), fresh=True)


@app.get("/api/episodes/{ep}/inbox")
def inbox(ep: str):
    return derive.inbox(_ep(ep))


@app.get("/api/episodes/{ep}/objects/{object_id}/history")
def object_history(ep: str, object_id: str):
    return store.object_history(_ep(ep), object_id)


@app.get("/api/episodes/{ep}/logs/decisions", response_class=PlainTextResponse)
def decisions(ep: str):
    return store.decision_log(_ep(ep))


@app.get("/api/episodes/{ep}/logs/defects")
def defects(ep: str):
    return store.defect_log(_ep(ep))


@app.get("/api/episodes/{ep}/tasks")
def tasks(ep: str):
    return store.tasks(_ep(ep))


@app.get("/api/workspace/history")
def history():
    return store.workspace_history()


# ---- built frontend (production mode); dev mode uses Vite's proxy instead
DIST = ROOT / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "No such API route.")
        f = (DIST / path).resolve()
        if path and DIST.resolve() in f.parents and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
