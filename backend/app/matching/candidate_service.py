from app.ai.embeddings.cosine import cosine_similarity
from app.ai.embeddings.deterministic import DeterministicEmbeddingProvider
from app.ai.embeddings.provider import EmbeddingProvider
from app.domain.entities.match import Match
from app.domain.entities.report import Report
from app.domain.enums import ReportType
from app.matching.explanations import build_explanation
from app.matching.scoring import category_compatible, score_reports
from app.repositories.interfaces.report_repository import ReportRepository


class CandidateService:
    def __init__(
        self,
        report_repository: ReportRepository,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self._repository = report_repository
        self._embedding_provider = embedding_provider or DeterministicEmbeddingProvider()

    def find_matches(self, source: Report, limit: int = 20) -> list[Match]:
        target_type = ReportType.FOUND if source.report_type == ReportType.LOST else ReportType.LOST
        candidates = self._repository.list_active_by_venue_and_type(
            source.venue_id,
            str(target_type),
        )
        source_embedding = self._embedding_provider.embed(
            source.normalised_attributes.canonical_description_en
        )

        matches: list[Match] = []
        for candidate in candidates:
            if candidate.report_id == source.report_id:
                continue
            if not category_compatible(source.category, candidate.category):
                continue
            candidate_embedding = self._embedding_provider.embed(
                candidate.normalised_attributes.canonical_description_en
            )
            semantic = cosine_similarity(source_embedding, candidate_embedding)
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
            matches.append(
                Match(
                    lost_report_id=lost_id,
                    found_report_id=found_id,
                    score=round(score, 4),
                    score_breakdown=breakdown,
                    matching_reasons=tuple(reasons),
                    conflicting_attributes=tuple(conflicts),
                    missing_information=tuple(missing),
                    matching_method="deterministic_embedding_fallback",
                    explanation=explanation,
                )
            )

        matches.sort(key=lambda match: match.score, reverse=True)
        return matches[:limit]
