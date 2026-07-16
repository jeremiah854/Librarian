from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from .db import session_scope
from .models import (
    Candidate,
    Recommendation,
    RecommendationEvidence,
    RecommendationRun,
    RecommendationSource,
    UserFeedback,
)
from .settings import Settings

FEEDBACK_ACTIONS = (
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
)
FILTER_ACTIONS = {
    "all": None,
    "unreviewed": {None},
    "wanted": {"wanted"},
    "liked": {"liked", "loved"},
    "hidden": {"hide", "disliked", "not_interested", "already_own", "wrong_match"},
}


@dataclass(slots=True)
class FeedbackChange:
    feedback_id: int | None
    candidate_id: int
    action: str | None
    created: bool = False
    replaced: bool = False
    removed: bool = False


def _latest_completed_run(session: Any) -> RecommendationRun | None:
    # Select only a successfully completed run, ignoring newer running or failed work.
    return session.scalar(
        select(RecommendationRun)
        .where(RecommendationRun.status == "completed")
        .order_by(RecommendationRun.completed_at.desc(), RecommendationRun.id.desc())
        .limit(1)
    )


def recommendation_review(
    settings: Settings | None = None,
    *,
    review_filter: str = "all",
    limit: int = 100,
) -> dict[str, Any]:
    # Build a database-only view of the latest completed recommendation run.
    if review_filter not in FILTER_ACTIONS:
        raise ValueError(f"Unknown recommendation filter: {review_filter}")
    settings = settings or Settings.from_env()
    with session_scope(settings) as session:
        run = _latest_completed_run(session)
        if run is None:
            return {"run": None, "recommendations": [], "counts": _empty_filter_counts()}
        recommendations = session.scalars(
            select(Recommendation)
            .options(
                selectinload(Recommendation.candidate),
                selectinload(Recommendation.evidence).selectinload(
                    RecommendationEvidence.library_item
                ),
                selectinload(Recommendation.sources).selectinload(
                    RecommendationSource.seed_library_item
                ),
            )
            .where(Recommendation.run_id == run.id)
            .order_by(
                Recommendation.final_score.desc(),
                Recommendation.rank.asc(),
                Recommendation.id.asc(),
            )
        ).all()
        candidate_ids = [recommendation.candidate_id for recommendation in recommendations]
        active_feedback = {
            feedback.candidate_id: feedback
            for feedback in session.scalars(
                select(UserFeedback).where(
                    UserFeedback.candidate_id.in_(candidate_ids),
                    UserFeedback.active.is_(True),
                )
            ).all()
        }
        review_rows = [
            _recommendation_row(recommendation, active_feedback.get(recommendation.candidate_id))
            for recommendation in recommendations
        ]
        counts = _filter_counts(review_rows)
        allowed_actions = FILTER_ACTIONS[review_filter]
        if allowed_actions is not None:
            review_rows = [row for row in review_rows if row["feedback_action"] in allowed_actions]
        review_rows = review_rows[: max(1, min(limit, 100))]
        return {
            "run": {
                "id": run.id,
                "provider": run.provider,
                "model": run.model,
                "completed_at": run.completed_at,
            },
            "recommendations": review_rows,
            "counts": counts,
        }


def _recommendation_row(
    recommendation: Recommendation, feedback: UserFeedback | None
) -> dict[str, Any]:
    # Convert persisted recommendation relationships into a template/API-safe structure.
    candidate = recommendation.candidate
    return {
        "id": recommendation.id,
        "run_id": recommendation.run_id,
        "candidate_id": candidate.id,
        "rank": recommendation.rank,
        "title": candidate.title,
        "year": candidate.year,
        "tmdb_id": candidate.tmdb_id,
        "poster_path": candidate.poster_path,
        "final_score": recommendation.final_score,
        "deterministic_score": recommendation.deterministic_score,
        "llm_score": recommendation.llm_score,
        "confidence": recommendation.confidence,
        "explanation": recommendation.explanation,
        "feedback_action": feedback.action if feedback else None,
        "evidence": [
            {
                "library_item_id": evidence.library_item_id,
                "title": evidence.library_item.title,
                "year": evidence.library_item.year,
                "similarity": evidence.similarity,
                "reason": evidence.reason,
            }
            for evidence in sorted(
                recommendation.evidence, key=lambda stored_evidence: -stored_evidence.similarity
            )
        ],
        "provenance": [
            {
                "source_type": source.source_type,
                "source_rank": source.source_rank,
                "source_score": source.source_score,
                "seed_library_item_id": source.seed_library_item_id,
                "seed_title": source.seed_library_item.title,
                "seed_year": source.seed_library_item.year,
            }
            for source in sorted(
                recommendation.sources,
                key=lambda stored_source: (
                    stored_source.source_type,
                    stored_source.source_rank,
                    stored_source.id,
                ),
            )
        ],
    }


def _empty_filter_counts() -> dict[str, int]:
    # Return stable zero counts for every dashboard filter.
    return {filter_name: 0 for filter_name in FILTER_ACTIONS}


def _filter_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    # Count rows according to the same feedback group semantics used by the page filters.
    counts = _empty_filter_counts()
    counts["all"] = len(rows)
    for row in rows:
        feedback_action = row["feedback_action"]
        for filter_name, allowed_actions in FILTER_ACTIONS.items():
            if filter_name != "all" and feedback_action in allowed_actions:
                counts[filter_name] += 1
    return counts


def set_feedback(
    candidate_id: int,
    action: str,
    *,
    rating: float | None = None,
    reason: str = "",
    settings: Settings | None = None,
) -> FeedbackChange:
    # Idempotently create or replace the single active feedback action for a candidate.
    if action not in FEEDBACK_ACTIONS:
        raise ValueError(f"Unsupported feedback action: {action}")
    settings = settings or Settings.from_env()
    with session_scope(settings) as session:
        _begin_feedback_write(session)
        candidate = session.get(Candidate, candidate_id)
        if candidate is None:
            raise LookupError("Candidate not found")
        current_feedback = session.scalar(
            select(UserFeedback).where(
                UserFeedback.candidate_id == candidate_id,
                UserFeedback.active.is_(True),
            )
        )
        if current_feedback is not None and current_feedback.action == action:
            current_feedback.rating = rating
            current_feedback.reason = reason
            current_feedback.updated_at = datetime.now(UTC)
            session.flush()
            return FeedbackChange(current_feedback.id, candidate_id, action)
        replaced = current_feedback is not None
        if current_feedback is not None:
            current_feedback.active = False
            current_feedback.updated_at = datetime.now(UTC)
            session.flush()
        new_feedback = UserFeedback(
            candidate_id=candidate_id,
            action=action,
            rating=rating,
            reason=reason,
            active=True,
        )
        session.add(new_feedback)
        session.flush()
        return FeedbackChange(
            new_feedback.id,
            candidate_id,
            action,
            created=not replaced,
            replaced=replaced,
        )


def remove_feedback(candidate_id: int, settings: Settings | None = None) -> FeedbackChange:
    # Idempotently deactivate the current candidate feedback while preserving its history.
    settings = settings or Settings.from_env()
    with session_scope(settings) as session:
        _begin_feedback_write(session)
        candidate = session.get(Candidate, candidate_id)
        if candidate is None:
            raise LookupError("Candidate not found")
        current_feedback = session.scalar(
            select(UserFeedback).where(
                UserFeedback.candidate_id == candidate_id,
                UserFeedback.active.is_(True),
            )
        )
        if current_feedback is None:
            return FeedbackChange(None, candidate_id, None)
        current_feedback.active = False
        current_feedback.updated_at = datetime.now(UTC)
        session.flush()
        return FeedbackChange(
            current_feedback.id,
            candidate_id,
            None,
            removed=True,
        )


def _begin_feedback_write(session: Any) -> None:
    # Serialize SQLite's read/replace/write sequence so concurrent requests observe
    # the previous commit instead of racing on the partial unique index.
    if session.bind.dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))
