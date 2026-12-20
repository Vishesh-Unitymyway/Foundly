import logging
from uuid import UUID, uuid5

from app.ai.embeddings.bedrock import EmbeddingProviderError
from app.ai.embeddings.cosine import cosine_similarity
from app.ai.embeddings.provider import EmbeddingProvider
from app.domain.entities.match import Match
from app.domain.entities.report import Report
from app.domain.enums import (
    FoundReportStatus,
    LostReportStatus,
    OrganizationStatus,
    ReportType,
)
from app.matching.explanations import build_explanation
from app.matching.scoring import category_compatible, score_reports
from app.repositories.interfaces.organization_repository import OrganizationRepository
from app.repositories.interfaces.report_repository import ReportRepository
from app.repositories.interfaces.venue_repository import VenueRepository

logger = logging.getLogger(__name__)
MATCH_NAMESPACE = UUID("c68bcfb7-4579-4c96-a337-a711cc04d0b9")


class CandidateService:
    def __init__(
        self,
        report_repository: ReportRepository,
        embedding_provider: EmbeddingProvider | None = None,
        venue_repository: VenueRepository | None = None,
        organization_repository: OrganizationRepository | None = None,
    ) -> None:
        self._repository = report_repository
        self._embedding_provider = embedding_provider
        self._venues = venue_repository
        self._organizations = organization_repository

    def find_matches(self, source: Report, limit: int = 20) -> list[Match]:
        if source.organization_id is None or not self._is_eligible(source):
            return []
        if self._organizations is not None:
            organization = self._organizations.get_by_id(source.organization_id)
            if organization is None or organization.status != OrganizationStatus.VERIFIED:
                return []
        target_type = ReportType.FOUND if source.report_type == ReportType.LOST else ReportType.LOST
        venue_ids = [source.venue_id]
        if self._venues is not None:
            venue_ids = [
                venue.venue_id
                for venue in self._venues.list_by_organization(source.organization_id)
            ]
        candidates = [
            candidate
            for venue_id in venue_ids
            for candidate in self._repository.list_active_by_venue_and_type(
                venue_id,
                str(target_type),
            )
        ]

        source_embedding = None
        provider_failed = False
        if self._embedding_provider is not None:
            try:
                source_embedding = self._embedding_provider.embed(self._embedding_text(source))
            except EmbeddingProviderError:
                logger.warning(
                    "Matching embedding provider unavailable; using deterministic fallback"
                )
                provider_failed = True

        matches: list[Match] = []
        seen_pairs: set[tuple[str, str]] = set()
        for candidate in candidates:
            if candidate.report_id == source.report_id:
                continue
            if candidate.organization_id != source.organization_id or not self._is_eligible(
                candidate
            ):
                continue
            if not category_compatible(source.category, candidate.category):
                continue
            pair = tuple(sorted((source.report_id, candidate.report_id)))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            semantic = None
            method = "deterministic_hybrid_fallback"
            if source_embedding is not None and not provider_failed:
                try:
                    candidate_embedding = self._embedding_provider.embed(
                        self._embedding_text(candidate)
                    )
                    semantic = cosine_similarity(source_embedding, candidate_embedding)
                    method = (
                        f"bedrock_embedding_hybrid:{self._embedding_provider.model_id}"
                        if hasattr(self._embedding_provider, "model_id")
                        else "bedrock_embedding_hybrid"
                    )
                except EmbeddingProviderError:
                    logger.warning(
                        "Matching embedding provider failed; using deterministic fallback"
                    )
                    provider_failed = True
            score, breakdown, reasons, conflicts, missing = score_reports(
                source,
                candidate,
                semantic_similarity=semantic,
            )
            lost_id = (
                source.report_id if source.report_type == ReportType.LOST else candidate.report_id
            )
            found_id = (
                candidate.report_id if source.report_type == ReportType.LOST else source.report_id
            )
            explanation = build_explanation(score, reasons, conflicts, missing)
            stable_match_id = str(uuid5(MATCH_NAMESPACE, f"{lost_id}#{found_id}"))
            matches.append(
                Match(
                    lost_report_id=lost_id,
                    found_report_id=found_id,
                    match_id=stable_match_id,
                    score=round(score, 4),
                    score_breakdown=breakdown,
                    matching_reasons=tuple(reasons),
                    conflicting_attributes=tuple(conflicts),
                    missing_information=tuple(missing),
                    matching_method=method,
                    explanation=explanation,
                )
            )

        matches.sort(key=lambda match: match.score, reverse=True)
        return matches[:limit]

    @staticmethod
    def _is_eligible(report: Report) -> bool:
        if report.report_type == ReportType.LOST:
            return report.status == LostReportStatus.ACTIVE
        return report.status in {FoundReportStatus.REPORTED, FoundReportStatus.IN_CUSTODY}

    @staticmethod
    def _embedding_text(report: Report) -> str:
        return " ".join(
            value
            for value in (
                report.item_name or "",
                report.category,
                report.public_description,
                report.normalised_attributes.brand or "",
                report.normalised_attributes.approximate_colour or "",
                report.location_zone or "",
            )
            if value
        )[:4000]
