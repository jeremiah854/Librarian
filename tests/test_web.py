from __future__ import annotations

import asyncio
import concurrent.futures
import socket
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from librarian.db import create_db_engine, session_scope, upgrade_database
from librarian.models import (
    Candidate,
    CandidateSource,
    LibraryItem,
    Recommendation,
    RecommendationEvidence,
    RecommendationRun,
    RecommendationSource,
    UserFeedback,
)
from librarian.recommendation_review import recommendation_review, set_feedback
from librarian.web import app, health


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            follow_redirects=kwargs.pop("follow_redirects", True),
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send_request())


def test_health_endpoint(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'web.db'}")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    payload = health()
    assert payload["status"] == "ok"
    assert payload["output_writable"] is True


def _candidate(title: str, tmdb_id: int, year: int | None = 2001) -> Candidate:
    # Build a minimally valid candidate for isolated web tests.
    return Candidate(
        tmdb_id=tmdb_id,
        title=title,
        normalized_title=title.casefold(),
        year=year,
    )


def _completed_run(
    *,
    completed_at: datetime | None = None,
    status: str = "completed",
) -> RecommendationRun:
    # Build a persisted recommendation run with explicit completion ordering.
    return RecommendationRun(
        status=status,
        provider="deterministic",
        completed_at=completed_at,
    )


def test_recommendations_page_handles_no_run(configured_settings) -> None:
    upgrade_database(configured_settings)
    response = request("GET", "/recommendations")
    assert response.status_code == 200
    assert "No completed recommendation run" in response.text


def test_latest_completed_run_ordering_evidence_provenance_and_escaping(
    configured_settings,
) -> None:
    upgrade_database(configured_settings)
    now = datetime.now(UTC)
    with session_scope(configured_settings) as session:
        owned = LibraryItem(
            media_type="movie",
            library_name="Movies",
            plex_rating_key="owned-web",
            title="Owned & Verified",
            normalized_title="owned verified",
            year=1999,
        )
        high_candidate = _candidate("High <script>alert(1)</script>", 1001)
        low_candidate = _candidate("Low score", 1002, year=None)
        session.add_all([owned, high_candidate, low_candidate])
        session.flush()
        session.add(
            CandidateSource(
                candidate_id=high_candidate.id,
                seed_library_item_id=owned.id,
                source_type="tmdb_recommendation",
                source_rank=2,
                source_score=0.7,
            )
        )
        older_run = _completed_run(completed_at=now - timedelta(days=1))
        selected_run = _completed_run(completed_at=now)
        newer_running_run = _completed_run(completed_at=None, status="running")
        session.add_all([older_run, selected_run, newer_running_run])
        session.flush()
        high_recommendation = Recommendation(
            run_id=selected_run.id,
            candidate_id=high_candidate.id,
            rank=2,
            deterministic_score=88,
            llm_score=None,
            final_score=91,
            confidence="high",
            explanation="Unsafe <img src=x onerror=alert(1)>",
            validated=True,
        )
        low_recommendation = Recommendation(
            run_id=selected_run.id,
            candidate_id=low_candidate.id,
            rank=1,
            deterministic_score=70,
            llm_score=65,
            final_score=72,
            confidence="medium",
            explanation="Lower score",
            validated=True,
        )
        session.add_all([high_recommendation, low_recommendation])
        session.flush()
        session.add(
            RecommendationEvidence(
                recommendation_id=high_recommendation.id,
                library_item_id=owned.id,
                similarity=0.91,
                reason="Verified <b>reason</b>",
            )
        )
        session.add(
            RecommendationSource(
                recommendation_id=high_recommendation.id,
                seed_library_item_id=owned.id,
                source_type="tmdb_recommendation",
                source_rank=2,
                source_score=0.7,
            )
        )

    response = request("GET", "/recommendations")
    assert response.status_code == 200
    assert f"Latest completed run <strong>#{selected_run.id}</strong>" in response.text
    assert response.text.index("High &lt;script&gt;") < response.text.index("Low score")
    assert "Owned &amp; Verified" in response.text
    assert "tmdb recommendation" in response.text
    assert "Not available" in response.text
    assert "<script>" not in response.text
    assert "<img src=x" not in response.text
    assert "Unsafe &lt;img src=x onerror=alert(1)&gt;" in response.text
    assert "Verified &lt;b&gt;reason&lt;/b&gt;" in response.text


def test_latest_completed_run_can_have_no_recommendations(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        session.add(_completed_run(completed_at=datetime.now(UTC)))

    response = request("GET", "/recommendations")
    assert response.status_code == 200
    assert "No recommendations in this view" in response.text


def test_feedback_creation_duplicate_replacement_removal_and_filters(
    configured_settings,
) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        candidate = _candidate("Feedback candidate", 2001)
        session.add(candidate)
        session.flush()
        candidate_id = candidate.id
        run = _completed_run(completed_at=datetime.now(UTC))
        session.add(run)
        session.flush()
        session.add(
            Recommendation(
                run_id=run.id,
                candidate_id=candidate_id,
                rank=1,
                deterministic_score=80,
                final_score=80,
                confidence="medium",
                explanation="Stored explanation",
                validated=True,
            )
        )

    created_response = request(
        "POST", "/api/feedback", json={"candidate_id": candidate_id, "action": "liked"}
    )
    assert created_response.status_code == 201
    duplicate_response = request(
        "POST", "/api/feedback", json={"candidate_id": candidate_id, "action": "liked"}
    )
    assert duplicate_response.status_code == 200
    assert duplicate_response.json()["id"] == created_response.json()["id"]
    with session_scope(configured_settings) as session:
        assert session.scalar(select(func.count()).select_from(UserFeedback)) == 1

    replacement_response = request(
        "POST", "/api/feedback", json={"candidate_id": candidate_id, "action": "hide"}
    )
    assert replacement_response.status_code == 200
    assert replacement_response.json()["replaced"] is True
    with session_scope(configured_settings) as session:
        feedback_rows = session.scalars(select(UserFeedback).order_by(UserFeedback.id)).all()
        assert [feedback.active for feedback in feedback_rows] == [False, True]
    hidden_page = request("GET", "/recommendations?filter=hidden")
    assert "Feedback candidate" in hidden_page.text
    assert "Current state: <strong>Hide</strong>" in hidden_page.text
    assert "Feedback candidate" not in request("GET", "/recommendations?filter=unreviewed").text

    removal_response = request("DELETE", f"/api/feedback/{candidate_id}")
    assert removal_response.status_code == 200
    assert removal_response.json()["action"] is None
    repeated_removal = request("DELETE", f"/api/feedback/{candidate_id}")
    assert repeated_removal.status_code == 200
    assert repeated_removal.json()["removed"] is False
    assert "Feedback candidate" in request("GET", "/recommendations?filter=unreviewed").text


def test_feedback_rejects_invalid_action_and_missing_candidate(configured_settings) -> None:
    upgrade_database(configured_settings)
    invalid_response = request(
        "POST", "/api/feedback", json={"candidate_id": 999, "action": "invalid"}
    )
    assert invalid_response.status_code == 422
    missing_response = request(
        "POST", "/api/feedback", json={"candidate_id": 999, "action": "liked"}
    )
    assert missing_response.status_code == 404
    assert request("DELETE", "/api/feedback/999").status_code == 404


def test_html_feedback_forms_work_without_javascript(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        candidate = _candidate("Form candidate", 3001)
        session.add(candidate)
        session.flush()
        candidate_id = candidate.id

    response = request(
        "POST",
        f"/recommendations/feedback/{candidate_id}/action/wanted",
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith(f"#candidate-{candidate_id}")
    remove_response = request(
        "POST",
        f"/recommendations/feedback/{candidate_id}/remove",
        follow_redirects=False,
    )
    assert remove_response.status_code == 303


def test_feedback_migration_keeps_only_newest_legacy_action_active(
    configured_settings,
) -> None:
    upgrade_database(configured_settings, revision="0002")
    with session_scope(configured_settings) as session:
        candidate = _candidate("Legacy feedback", 4001)
        session.add(candidate)
        session.flush()
        candidate_id = candidate.id
    engine = create_db_engine(configured_settings)
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO user_feedback
                    (candidate_id, library_item_id, action, rating, reason, created_at)
                VALUES
                    (:candidate_id, NULL, 'liked', NULL, '', '2026-01-01 00:00:00'),
                    (:candidate_id, NULL, 'hide', NULL, '', '2026-02-01 00:00:00'),
                    (:candidate_id, NULL, 'loved', NULL, '', '2026-02-01 00:00:00')
                """
            ),
            {"candidate_id": candidate_id},
        )

    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        feedback_rows = session.scalars(select(UserFeedback).order_by(UserFeedback.id)).all()
        assert [(row.action, row.active) for row in feedback_rows] == [
            ("liked", False),
            ("hide", False),
            ("loved", True),
        ]


def test_partial_unique_index_rejects_two_active_rows(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        candidate = _candidate("Unique feedback", 5001)
        session.add(candidate)
        session.flush()
        candidate_id = candidate.id
        session.add(UserFeedback(candidate_id=candidate_id, action="liked", active=True))

    try:
        with session_scope(configured_settings) as session:
            session.add(UserFeedback(candidate_id=candidate_id, action="hide", active=True))
    except IntegrityError:
        pass
    else:
        raise AssertionError("SQLite partial unique index accepted two active rows")

    with session_scope(configured_settings) as session:
        session.add(UserFeedback(candidate_id=candidate_id, action="hide", active=False))


def test_concurrent_conflicting_feedback_is_serialized(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        candidate = _candidate("Concurrent feedback", 5002)
        session.add(candidate)
        session.flush()
        candidate_id = candidate.id

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        changes = list(
            executor.map(
                lambda action: set_feedback(candidate_id, action, settings=configured_settings),
                ("liked", "hide"),
            )
        )

    assert {change.action for change in changes} == {"liked", "hide"}
    with session_scope(configured_settings) as session:
        rows = session.scalars(select(UserFeedback).order_by(UserFeedback.id)).all()
        assert sum(row.active for row in rows) == 1
        assert len(rows) == 2


def test_feedback_rejects_cross_origin_browser_submission(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        candidate = _candidate("CSRF feedback", 5003)
        session.add(candidate)
        session.flush()
        candidate_id = candidate.id

    response = request(
        "POST",
        "/api/feedback",
        headers={"Origin": "https://attacker.example"},
        json={"candidate_id": candidate_id, "action": "liked"},
    )
    assert response.status_code == 403


def test_filtering_and_counts_include_rows_below_display_limit(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        run = _completed_run(completed_at=datetime.now(UTC))
        session.add(run)
        session.flush()
        for index in range(101):
            candidate = _candidate(f"Candidate {index}", 6000 + index)
            session.add(candidate)
            session.flush()
            session.add(
                Recommendation(
                    run_id=run.id,
                    candidate_id=candidate.id,
                    rank=index + 1,
                    deterministic_score=101 - index,
                    final_score=101 - index,
                    confidence="medium",
                    validated=True,
                )
            )
            if index == 100:
                session.add(UserFeedback(candidate_id=candidate.id, action="hide", active=True))

    review = recommendation_review(configured_settings, review_filter="hidden")
    assert review["counts"]["all"] == 101
    assert review["counts"]["hidden"] == 1
    assert [row["title"] for row in review["recommendations"]] == ["Candidate 100"]


def test_provenance_snapshot_survives_candidate_source_refresh(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        owned = LibraryItem(
            media_type="movie",
            library_name="Movies",
            plex_rating_key="source-snapshot",
            title="Snapshot Seed",
            normalized_title="snapshot seed",
        )
        candidate = _candidate("Snapshot candidate", 7001)
        run = _completed_run(completed_at=datetime.now(UTC))
        session.add_all([owned, candidate, run])
        session.flush()
        recommendation = Recommendation(
            run_id=run.id,
            candidate_id=candidate.id,
            rank=1,
            deterministic_score=80,
            final_score=80,
            confidence="medium",
            validated=True,
        )
        session.add(recommendation)
        session.flush()
        session.add(
            RecommendationSource(
                recommendation_id=recommendation.id,
                seed_library_item_id=owned.id,
                source_type="tmdb_similar",
                source_rank=1,
                source_score=0.8,
            )
        )

    review = recommendation_review(configured_settings)
    assert review["recommendations"][0]["provenance"][0]["seed_title"] == "Snapshot Seed"


def test_page_rendering_never_opens_network_connection(configured_settings, monkeypatch) -> None:
    upgrade_database(configured_settings)

    def fail_network(*args, **kwargs):
        raise AssertionError("rendering attempted an external connection")

    monkeypatch.setattr(socket, "create_connection", fail_network)
    assert request("GET", "/recommendations").status_code == 200


def test_review_query_count_is_constant(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        run = _completed_run(completed_at=datetime.now(UTC))
        session.add(run)
        session.flush()
        for index in range(12):
            candidate = _candidate(f"Query candidate {index}", 8000 + index)
            session.add(candidate)
            session.flush()
            session.add(
                Recommendation(
                    run_id=run.id,
                    candidate_id=candidate.id,
                    rank=index + 1,
                    deterministic_score=80,
                    final_score=80,
                    confidence="medium",
                    validated=True,
                )
            )

    statements = 0

    def count_selects(*args) -> None:
        nonlocal statements
        if args[2].lstrip().upper().startswith("SELECT"):
            statements += 1

    event.listen(Engine, "before_cursor_execute", count_selects)
    try:
        recommendation_review(configured_settings)
    finally:
        event.remove(Engine, "before_cursor_execute", count_selects)
    assert statements <= 8
