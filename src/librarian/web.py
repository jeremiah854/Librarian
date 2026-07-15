from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Response, status
from fastapi.responses import FileResponse, HTMLResponse

from . import __version__
from .jobs import JobManager
from .runner import analyze_library, export_library, output_files, refresh_all
from .settings import Settings

LOG = logging.getLogger(__name__)
app = FastAPI(title="Plex Librarian", version=__version__)
jobs = JobManager(
    {
        "export": export_library,
        "analyze": analyze_library,
        "refresh": refresh_all,
    }
)


def _read_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        LOG.warning("Could not read %s: %s", path, exc)
        return None


@app.get("/health")
def health() -> dict[str, object]:
    settings = Settings.from_env()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    return {
        "status": "ok",
        "version": __version__,
        "output_dir": str(settings.output_dir),
        "output_writable": os.access(settings.output_dir, os.W_OK),
        "report_exists": (settings.output_dir / "phase2_report.html").exists(),
        "job": jobs.snapshot(),
    }


@app.get("/api/status")
def api_status() -> dict[str, object]:
    settings = Settings.from_env()
    return {
        "version": __version__,
        "job": jobs.snapshot(),
        "summary": _read_json(settings.output_dir / "library_summary.json"),
        "profile": _read_json(settings.output_dir / "collection_profile.json"),
        "files": output_files(settings),
    }


@app.post("/api/jobs/{operation}", status_code=status.HTTP_202_ACCEPTED)
def start_job(operation: str) -> dict[str, object]:
    if operation not in {"export", "analyze", "refresh"}:
        raise HTTPException(status_code=404, detail="Unknown operation")
    try:
        return jobs.start(operation)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/report")
def report() -> FileResponse:
    path = Settings.from_env().output_dir / "phase2_report.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No report has been generated")
    return FileResponse(path, media_type="text/html")


DASHBOARD = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Plex Librarian</title>
<style>
:root{color-scheme:dark}body{font-family:system-ui,sans-serif;margin:0;background:#0f1115;color:#eceff4}
header{padding:1.4rem 2rem;border-bottom:1px solid #2b3038;display:flex;justify-content:space-between;align-items:center}
main{max-width:1500px;margin:auto;padding:1.5rem}.controls{display:flex;gap:.7rem;flex-wrap:wrap;margin-bottom:1rem}
button,a.button{border:1px solid #4b5563;background:#202631;color:#fff;border-radius:8px;padding:.65rem .9rem;text-decoration:none;cursor:pointer}
button.primary{background:#9b6b16;border-color:#bf8520}.status{padding:.8rem 1rem;background:#181c23;border:1px solid #303641;border-radius:10px;margin-bottom:1rem}
iframe{width:100%;height:78vh;border:1px solid #303641;border-radius:10px;background:#111}.muted{color:#aab2bf}code{font-family:ui-monospace,monospace}
</style></head><body>
<header><div><strong>Plex Librarian</strong> <span class="muted">v__VERSION__</span></div><div id="clock"></div></header>
<main><div class="controls"><button class="primary" onclick="runJob('refresh')">Refresh Plex + Analyze</button><button onclick="runJob('export')">Export</button><button onclick="runJob('analyze')">Analyze Existing Export</button><a class="button" href="/report" target="_blank">Open Report</a></div>
<div class="status" id="status">Loading status…</div><iframe id="report" src="/report"></iframe></main>
<script>
async function loadStatus(){try{const r=await fetch('/api/status');const d=await r.json();const j=d.job||{};let text=j.running?`Running ${j.operation} since ${j.started_at}`:`Idle`;
if(j.finished_at)text+=` · last ${j.operation}: exit ${j.exit_code} at ${j.finished_at}`;if(j.error)text+=` · ${j.error}`;document.getElementById('status').textContent=text;}catch(e){document.getElementById('status').textContent='Status unavailable: '+e;}}
async function runJob(name){const r=await fetch('/api/jobs/'+name,{method:'POST'});if(!r.ok){const d=await r.json();alert(d.detail||'Could not start job');}await loadStatus();}
setInterval(loadStatus,3000);setInterval(()=>document.getElementById('clock').textContent=new Date().toLocaleString(),1000);loadStatus();
</script></body></html>'''


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(DASHBOARD.replace("__VERSION__", __version__))


def run_web() -> None:
    settings = Settings.from_env()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    uvicorn.run(
        "librarian.web:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )
