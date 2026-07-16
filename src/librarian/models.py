from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


library_item_genres = Table(
    "library_item_genres",
    Base.metadata,
    Column(
        "library_item_id",
        ForeignKey("library_items.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "genre_id",
        ForeignKey("genres.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


collection_items = Table(
    "collection_items",
    Base.metadata,
    Column(
        "collection_id",
        ForeignKey("collections.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "library_item_id",
        ForeignKey("library_items.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class LibraryItem(Base):
    __tablename__ = "library_items"
    __table_args__ = (
        UniqueConstraint("media_type", "plex_rating_key", name="uq_library_item_plex"),
        Index("ix_library_item_title_year", "normalized_title", "year"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    media_type: Mapped[str] = mapped_column(String(24), index=True)
    library_name: Mapped[str] = mapped_column(String(255), default="", index=True)
    plex_rating_key: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(500), index=True)
    normalized_title: Mapped[str] = mapped_column(String(500), index=True)
    sort_title: Mapped[str] = mapped_column(String(500), default="")
    original_title: Mapped[str] = mapped_column(String(500), default="")
    year: Mapped[int | None] = mapped_column(Integer, index=True)
    edition: Mapped[str] = mapped_column(String(255), default="")
    content_rating: Mapped[str] = mapped_column(String(64), default="")
    studio: Mapped[str] = mapped_column(String(255), default="", index=True)
    tagline: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    duration_minutes: Mapped[float | None] = mapped_column(Float)
    critic_rating: Mapped[float | None] = mapped_column(Float)
    audience_rating: Mapped[float | None] = mapped_column(Float)
    user_rating: Mapped[float | None] = mapped_column(Float)
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    imdb_id: Mapped[str | None] = mapped_column(String(32), index=True)
    tmdb_id: Mapped[int | None] = mapped_column(Integer, index=True)
    tvdb_id: Mapped[int | None] = mapped_column(Integer, index=True)
    plex_guid: Mapped[str] = mapped_column(String(255), default="")
    added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    originally_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_hash: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    genres: Mapped[list[Genre]] = relationship(
        secondary=library_item_genres,
        back_populates="library_items",
        lazy="selectin",
    )
    credits: Mapped[list[Credit]] = relationship(
        back_populates="library_item",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    media_variants: Mapped[list[MediaVariant]] = relationship(
        back_populates="library_item",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    collections: Mapped[list[Collection]] = relationship(
        secondary=collection_items,
        back_populates="library_items",
    )


class Genre(Base):
    __tablename__ = "genres"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    library_items: Mapped[list[LibraryItem]] = relationship(
        secondary=library_item_genres,
        back_populates="genres",
    )


class Credit(Base):
    __tablename__ = "credits"
    __table_args__ = (
        UniqueConstraint(
            "library_item_id", "role", "person_name", name="uq_credit_item_role_person"
        ),
        Index("ix_credit_person_role", "person_name", "role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    library_item_id: Mapped[int] = mapped_column(
        ForeignKey("library_items.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(32), index=True)
    person_name: Mapped[str] = mapped_column(String(255), index=True)
    billing_order: Mapped[int | None] = mapped_column(Integer)
    library_item: Mapped[LibraryItem] = relationship(back_populates="credits")


class MediaVariant(Base):
    __tablename__ = "media_variants"

    id: Mapped[int] = mapped_column(primary_key=True)
    library_item_id: Mapped[int] = mapped_column(
        ForeignKey("library_items.id", ondelete="CASCADE"), index=True
    )
    media_count: Mapped[int] = mapped_column(Integer, default=0)
    edition_count: Mapped[int] = mapped_column(Integer, default=0)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    total_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    total_size_gb: Mapped[float] = mapped_column(Float, default=0.0)
    video_resolutions_json: Mapped[str] = mapped_column(Text, default="[]")
    video_codecs_json: Mapped[str] = mapped_column(Text, default="[]")
    dynamic_ranges_json: Mapped[str] = mapped_column(Text, default="[]")
    containers_json: Mapped[str] = mapped_column(Text, default="[]")
    bitrates_json: Mapped[str] = mapped_column(Text, default="[]")
    audio_codecs_json: Mapped[str] = mapped_column(Text, default="[]")
    audio_channels_json: Mapped[str] = mapped_column(Text, default="[]")
    audio_layouts_json: Mapped[str] = mapped_column(Text, default="[]")
    file_paths_json: Mapped[str] = mapped_column(Text, default="[]")
    library_item: Mapped[LibraryItem] = relationship(back_populates="media_variants")


class Collection(Base):
    __tablename__ = "collections"
    __table_args__ = (
        UniqueConstraint("library_name", "title", name="uq_collection_library_title"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    library_name: Mapped[str] = mapped_column(String(255), default="", index=True)
    plex_rating_key: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(500), index=True)
    normalized_title: Mapped[str] = mapped_column(String(500), index=True)
    subtype: Mapped[str] = mapped_column(String(64), default="")
    smart: Mapped[bool] = mapped_column(Boolean, default=False)
    child_count: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    library_items: Mapped[list[LibraryItem]] = relationship(
        secondary=collection_items,
        back_populates="collections",
    )


class ProviderRecord(Base):
    __tablename__ = "provider_records"
    __table_args__ = (
        UniqueConstraint("provider", "entity_type", "external_id", name="uq_provider_entity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), index=True)
    external_id: Mapped[str] = mapped_column(String(128), index=True)
    library_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("library_items.id", ondelete="SET NULL"), index=True
    )
    candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="SET NULL"), index=True
    )
    http_status: Mapped[int] = mapped_column(Integer, default=200)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    payload_hash: Mapped[str] = mapped_column(String(64), default="")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Candidate(Base):
    __tablename__ = "candidates"
    __table_args__ = (Index("ix_candidate_title_year", "normalized_title", "year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tmdb_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    imdb_id: Mapped[str | None] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(500), index=True)
    normalized_title: Mapped[str] = mapped_column(String(500), index=True)
    year: Mapped[int | None] = mapped_column(Integer, index=True)
    overview: Mapped[str] = mapped_column(Text, default="")
    genres_json: Mapped[str] = mapped_column(Text, default="[]")
    keywords_json: Mapped[str] = mapped_column(Text, default="[]")
    directors_json: Mapped[str] = mapped_column(Text, default="[]")
    actors_json: Mapped[str] = mapped_column(Text, default="[]")
    vote_average: Mapped[float | None] = mapped_column(Float)
    vote_count: Mapped[int] = mapped_column(Integer, default=0)
    popularity: Mapped[float] = mapped_column(Float, default=0.0)
    poster_path: Mapped[str] = mapped_column(String(255), default="")
    original_language: Mapped[str] = mapped_column(String(16), default="")
    provider_payload_hash: Mapped[str] = mapped_column(String(64), default="")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    sources: Mapped[list[CandidateSource]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CandidateSource(Base):
    __tablename__ = "candidate_sources"
    __table_args__ = (
        UniqueConstraint(
            "candidate_id",
            "seed_library_item_id",
            "source_type",
            name="uq_candidate_seed_source",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    seed_library_item_id: Mapped[int] = mapped_column(
        ForeignKey("library_items.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    source_rank: Mapped[int] = mapped_column(Integer)
    source_score: Mapped[float] = mapped_column(Float)
    candidate: Mapped[Candidate] = relationship(back_populates="sources")
    seed_library_item: Mapped[LibraryItem] = relationship()


class Embedding(Base):
    __tablename__ = "embeddings"
    __table_args__ = (
        UniqueConstraint(
            "entity_type", "entity_id", "provider", "model", name="uq_embedding_entity"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    provider: Mapped[str] = mapped_column(String(32), default="ollama")
    model: Mapped[str] = mapped_column(String(128), index=True)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    dimensions: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    vector_norm: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExternalRating(Base):
    __tablename__ = "external_ratings"
    __table_args__ = (
        UniqueConstraint(
            "entity_type",
            "entity_id",
            "provider",
            "rating_type",
            name="uq_external_rating_entity_provider",
        ),
        Index("ix_external_rating_lookup", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    provider: Mapped[str] = mapped_column(String(40), index=True)
    rating_type: Mapped[str] = mapped_column(String(40), index=True)
    score: Mapped[float] = mapped_column(Float)
    scale: Mapped[float] = mapped_column(Float, default=10.0)
    normalized_score: Mapped[float] = mapped_column(Float, index=True)
    vote_count: Mapped[int | None] = mapped_column(Integer)
    source_label: Mapped[str] = mapped_column(String(120), default="")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecommendationRun(Base):
    __tablename__ = "recommendation_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="deterministic")
    model: Mapped[str] = mapped_column(String(128), default="")
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str] = mapped_column(Text, default="")
    recommendations: Mapped[list[Recommendation]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        UniqueConstraint("run_id", "candidate_id", name="uq_recommendation_run_candidate"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("recommendation_runs.id", ondelete="CASCADE"), index=True
    )
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    rank: Mapped[int] = mapped_column(Integer, index=True)
    deterministic_score: Mapped[float] = mapped_column(Float)
    llm_score: Mapped[float | None] = mapped_column(Float)
    final_score: Mapped[float] = mapped_column(Float, index=True)
    confidence: Mapped[str] = mapped_column(String(16), default="medium")
    explanation: Mapped[str] = mapped_column(Text, default="")
    strengths_json: Mapped[str] = mapped_column(Text, default="[]")
    concerns_json: Mapped[str] = mapped_column(Text, default="[]")
    validated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    run: Mapped[RecommendationRun] = relationship(back_populates="recommendations")
    candidate: Mapped[Candidate] = relationship()
    evidence: Mapped[list[RecommendationEvidence]] = relationship(
        back_populates="recommendation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    sources: Mapped[list[RecommendationSource]] = relationship(
        back_populates="recommendation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecommendationEvidence(Base):
    __tablename__ = "recommendation_evidence"
    __table_args__ = (
        UniqueConstraint("recommendation_id", "library_item_id", name="uq_recommendation_evidence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recommendation_id: Mapped[int] = mapped_column(
        ForeignKey("recommendations.id", ondelete="CASCADE"), index=True
    )
    library_item_id: Mapped[int] = mapped_column(
        ForeignKey("library_items.id", ondelete="CASCADE"), index=True
    )
    similarity: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[Recommendation] = relationship(back_populates="evidence")
    library_item: Mapped[LibraryItem] = relationship()


class RecommendationSource(Base):
    __tablename__ = "recommendation_sources"
    __table_args__ = (
        UniqueConstraint(
            "recommendation_id",
            "seed_library_item_id",
            "source_type",
            name="uq_recommendation_seed_source",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recommendation_id: Mapped[int] = mapped_column(
        ForeignKey("recommendations.id", ondelete="CASCADE"), index=True
    )
    seed_library_item_id: Mapped[int] = mapped_column(
        ForeignKey("library_items.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    source_rank: Mapped[int] = mapped_column(Integer)
    source_score: Mapped[float] = mapped_column(Float)
    recommendation: Mapped[Recommendation] = relationship(back_populates="sources")
    seed_library_item: Mapped[LibraryItem] = relationship()


class UserFeedback(Base):
    __tablename__ = "user_feedback"
    __table_args__ = (
        Index(
            "uq_user_feedback_active_candidate",
            "candidate_id",
            unique=True,
            sqlite_where=text("candidate_id IS NOT NULL AND active = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="SET NULL"), index=True
    )
    library_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("library_items.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(40), index=True)
    rating: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    source_path: Mapped[str] = mapped_column(Text, default="")
    rows_seen: Mapped[int] = mapped_column(Integer, default=0)
    rows_created: Mapped[int] = mapped_column(Integer, default=0)
    rows_updated: Mapped[int] = mapped_column(Integer, default=0)
    rows_unchanged: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str] = mapped_column(Text, default="")


MODEL_TYPES: tuple[type[Any], ...] = (
    LibraryItem,
    Genre,
    Credit,
    MediaVariant,
    Collection,
    ProviderRecord,
    Candidate,
    CandidateSource,
    Embedding,
    ExternalRating,
    RecommendationRun,
    Recommendation,
    RecommendationEvidence,
    RecommendationSource,
    UserFeedback,
    SyncRun,
)
