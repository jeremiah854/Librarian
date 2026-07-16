from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import __version__
from .db import database_summary, upgrade_database
from .jobs import JobManager
from .recommendation_review import (
    FEEDBACK_ACTIONS,
    FILTER_ACTIONS,
    recommendation_review,
    remove_feedback,
    set_feedback,
)
from .recommendations import latest_recommendations
from .runner import (
    analyze_library,
    build_candidates,
    embed_library,
    enrich_tmdb,
    export_library,
    import_database,
    intelligence_pipeline,
    output_files,
    recommend_library,
    refresh_all,
)
from .settings import Settings

LOG = logging.getLogger(__name__)
app = FastAPI(title="Plex Librarian", version=__version__)
PACKAGE_DIRECTORY = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=PACKAGE_DIRECTORY / "templates")
app.mount(
    "/static",
    StaticFiles(directory=PACKAGE_DIRECTORY / "static"),
    name="static",
)
jobs = JobManager(
    {
        "export": export_library,
        "import": import_database,
        "analyze": analyze_library,
        "refresh": refresh_all,
        "enrich": enrich_tmdb,
        "candidates": build_candidates,
        "embed": embed_library,
        "recommend": recommend_library,
        "intelligence": intelligence_pipeline,
    }
)


class FeedbackRequest(BaseModel):
    candidate_id: int
    action: Literal[
        "wanted",
        "loved",
        "liked",
        "disliked",
        "not_interested",
        "hide",
        "already_own",
        "more_like_this",
        "less_like_this",
        "wrong_match",
    ]
    rating: float | None = Field(default=None, ge=0, le=10)
    reason: str = Field(default="", max_length=2000)


def _require_same_origin(request: Request) -> None:
    """Reject browser cross-origin writes while allowing non-browser API clients."""
    origin = request.headers.get("origin")
    if origin is None:
        return
    origin_parts = urlsplit(origin)
    if origin_parts.scheme not in {"http", "https"} or origin_parts.netloc != request.url.netloc:
        raise HTTPException(status_code=403, detail="Cross-origin request rejected")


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
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    return {
        "status": "ok",
        "version": __version__,
        "output_dir": str(settings.output_dir),
        "output_writable": os.access(settings.output_dir, os.W_OK),
        "config_writable": os.access(settings.config_dir, os.W_OK),
        "legacy_report_exists": (settings.output_dir / "phase2_report.html").exists(),
        "dynamic_report_exists": (settings.output_dir / "recommendations_dynamic.html").exists(),
        "database": database_summary(settings),
        "job": jobs.snapshot(),
    }


@app.get("/api/status")
def api_status() -> dict[str, object]:
    settings = Settings.from_env()
    return {
        "version": __version__,
        "job": jobs.snapshot(),
        "database": database_summary(settings),
        "summary": _read_json(settings.output_dir / "library_summary.json"),
        "profile": _read_json(settings.output_dir / "collection_profile.json"),
        "files": output_files(settings),
    }


@app.get("/api/recommendations")
def api_recommendations(limit: int = 25) -> dict[str, object]:
    limit = max(1, min(limit, 100))
    return {"recommendations": latest_recommendations(limit=limit)}


@app.post("/api/feedback")
async def api_feedback(payload: FeedbackRequest, request: Request) -> JSONResponse:
    # Store one active action per candidate and report whether it was newly created.
    try:
        _require_same_origin(request)
        change = set_feedback(
            payload.candidate_id,
            payload.action,
            rating=payload.rating,
            reason=payload.reason,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    response_status = status.HTTP_201_CREATED if change.created else status.HTTP_200_OK
    return JSONResponse(
        {
            "id": change.feedback_id,
            "candidate_id": change.candidate_id,
            "action": change.action,
            "created": change.created,
            "replaced": change.replaced,
        },
        status_code=response_status,
    )


@app.delete("/api/feedback/{candidate_id}")
async def api_remove_feedback(candidate_id: int, request: Request) -> dict[str, object]:
    # Remove the current state idempotently while preserving inactive feedback history.
    try:
        _require_same_origin(request)
        change = remove_feedback(candidate_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "id": change.feedback_id,
        "candidate_id": change.candidate_id,
        "action": None,
        "removed": change.removed,
    }


@app.get("/recommendations", response_class=HTMLResponse)
async def recommendations_page(
    request: Request,
    filter: Literal["all", "unreviewed", "wanted", "liked", "hidden"] = "all",
) -> HTMLResponse:
    # Render the recommendation review solely from persisted SQLite records.
    review = recommendation_review(review_filter=filter)
    return templates.TemplateResponse(
        request=request,
        name="recommendations.html",
        context={
            "review": review,
            "current_filter": filter,
            "filters": FILTER_ACTIONS,
            "filter_labels": {
                "all": "All recommendations",
                "unreviewed": "Unreviewed",
                "wanted": "Wanted",
                "liked": "Liked or loved",
                "hidden": "Hidden or rejected",
            },
            "feedback_actions": FEEDBACK_ACTIONS,
            "feedback_labels": {
                action: action.replace("_", " ").title() for action in FEEDBACK_ACTIONS
            },
        },
    )


@app.post("/recommendations/feedback/{candidate_id}/action/{action}")
async def recommendations_feedback(
    candidate_id: int, action: str, request: Request
) -> RedirectResponse:
    # Support feedback submission with ordinary HTML forms and no JavaScript requirement.
    if action not in FEEDBACK_ACTIONS:
        raise HTTPException(status_code=422, detail="Unsupported feedback action")
    try:
        _require_same_origin(request)
        set_feedback(candidate_id, action)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RedirectResponse(
        url=f"/recommendations#candidate-{candidate_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.post("/recommendations/feedback/{candidate_id}/remove")
async def recommendations_remove_feedback(candidate_id: int, request: Request) -> RedirectResponse:
    # Support feedback removal through a progressively enhanced HTML form.
    try:
        _require_same_origin(request)
        remove_feedback(candidate_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RedirectResponse(
        url=f"/recommendations#candidate-{candidate_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.post("/api/jobs/{operation}", status_code=status.HTTP_202_ACCEPTED)
def start_job(operation: str) -> dict[str, object]:
    if operation not in {
        "export",
        "import",
        "analyze",
        "refresh",
        "enrich",
        "candidates",
        "embed",
        "recommend",
        "intelligence",
    }:
        raise HTTPException(status_code=404, detail="Unknown operation")
    try:
        return jobs.start(operation)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/report")
def report() -> FileResponse:
    path = Settings.from_env().output_dir / "phase2_report.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No legacy report has been generated")
    return FileResponse(path, media_type="text/html")


@app.get("/recommendations-report")
def recommendations_report() -> FileResponse:
    path = Settings.from_env().output_dir / "recommendations_dynamic.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No dynamic report has been generated")
    return FileResponse(path, media_type="text/html")


DASHBOARD = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Plex Librarian</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{font-family:system-ui,sans-serif;margin:0;background:#0f1115;color:#eceff4}
header{padding:1.3rem 2rem;border-bottom:1px solid #2b3038;display:flex;justify-content:space-between;align-items:center}
main{max-width:1500px;margin:auto;padding:1.5rem}.controls{display:flex;gap:.65rem;flex-wrap:wrap;margin-bottom:1rem}
button,a.button{border:1px solid #4b5563;background:#202631;color:#fff;border-radius:8px;padding:.65rem .9rem;text-decoration:none;cursor:pointer}
button.primary{background:#9b6b16;border-color:#bf8520}.status,.metrics{padding:.85rem 1rem;background:#181c23;border:1px solid #303641;border-radius:10px;margin-bottom:1rem}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:1rem}.metric strong{display:block;font-size:1.4rem}.muted{color:#aab2bf}
iframe{width:100%;height:72vh;border:1px solid #303641;border-radius:10px;background:#111}code{font-family:ui-monospace,monospace}
</style></head><body>
<header><div><strong>Plex Librarian</strong> <span class="muted">v__VERSION__</span></div><div id="clock"></div></header>
<main><div class="controls">
<button class="primary" onclick="runJob('intelligence')">Build Intelligence</button>
<button onclick="runJob('refresh')">Refresh Plex + SQL</button><button onclick="runJob('enrich')">TMDb Enrich</button>
<button onclick="runJob('candidates')">Candidates</button><button onclick="runJob('embed')">Embeddings</button>
<button onclick="runJob('recommend')">Recommendations</button>
<a class="button" href="/recommendations-report" target="_blank">Open Dynamic Report</a>
<a class="button" href="/recommendations">Review Recommendations</a>
<a class="button" href="/report" target="_blank">Open Legacy Report</a></div>
<div class="status" id="status">Loading status…</div><div class="metrics" id="metrics"></div>
<iframe id="report" src="/recommendations-report"></iframe></main>
<script>
async function loadStatus(){try{const r=await fetch('/api/status');const d=await r.json();const j=d.job||{};let text=j.running?`Running ${j.operation} since ${j.started_at}`:'Idle';
if(j.finished_at)text+=` · last ${j.operation}: exit ${j.exit_code} at ${j.finished_at}`;if(j.error)text+=` · ${j.error}`;document.getElementById('status').textContent=text;
const c=(d.database||{}).counts||{};document.getElementById('metrics').innerHTML=[['Library items',c.library_items||0],['Candidates',c.candidates||0],['Embeddings',c.embeddings||0],['Recommendations',c.recommendations||0]].map(x=>`<div class="metric"><strong>${x[1]}</strong><span class="muted">${x[0]}</span></div>`).join('');}catch(e){document.getElementById('status').textContent='Status unavailable: '+e;}}
async function runJob(name){const r=await fetch('/api/jobs/'+name,{method:'POST'});if(!r.ok){const d=await r.json();alert(d.detail||'Could not start job');}await loadStatus();}
setInterval(loadStatus,3000);setInterval(()=>document.getElementById('clock').textContent=new Date().toLocaleString(),1000);loadStatus();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(DASHBOARD.replace("__VERSION__", __version__))


def run_web() -> None:
    settings = Settings.from_env()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database(settings)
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
