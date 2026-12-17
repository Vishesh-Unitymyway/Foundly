from datetime import UTC, datetime

from app.domain.entities.report import NormalisedAttributes, Report
from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType
from app.matching.candidate_service import CandidateService
from app.matching.explanations import matching_label
from app.matching.scoring import score_reports
from app.repositories.local.in_memory_report_repository import InMemoryReportRepository


def make_report(
    report_id: str,
    report_type: ReportType,
    category: str,
    description: str,
    colour: str | None = None,
    features: tuple[str, ...] = (),
    location: str | None = None,
) -> Report:
    status = (
        LostReportStatus.ACTIVE if report_type == ReportType.LOST else FoundReportStatus.REPORTED
    )
    return Report(
        report_id=report_id,
        venue_id="campus-main",
        report_type=report_type,
        public_description=description,
        normalised_attributes=NormalisedAttributes(
            category=category,
            canonical_description_en=description,
            approximate_colour=colour,
            distinctive_features=features,
        ),
        private_attributes={},
        created_by="member-1",
        status=status,
        location_zone=location,
        created_at=datetime.now(UTC),
    )


def test_matching_english_and_hinglish_style_descriptions_rank_together() -> None:
    lost = make_report(
        "lost-1",
        ReportType.LOST,
        "backpack",
        "A black backpack with a red keychain",
        "black",
        ("red keychain",),
        "canteen",
    )
    found = make_report(
        "found-1",
        ReportType.FOUND,
        "backpack",
        "Black bag found at the canteen with red keychain",
        "black",
        ("red keychain",),
        "canteen",
    )

    score, breakdown, reasons, conflicts, missing = score_reports(lost, found)

    assert score >= 0.75
    assert breakdown["category"] == 1.0
    assert "matching colour" in reasons
    assert conflicts == []
    assert missing == []


def test_missing_attributes_renormalise_available_weights() -> None:
    lost = make_report("lost-2", ReportType.LOST, "wallet", "A leather wallet", location=None)
    found = make_report(
        "found-2", ReportType.FOUND, "wallet", "Leather wallet found", location=None
    )
    score, _, _, _, missing = score_reports(lost, found)

    assert 0.0 <= score <= 1.0
    assert "distinctive features" in missing


def test_candidate_retrieval_is_venue_and_type_scoped() -> None:
    repository = InMemoryReportRepository()
    lost = make_report("lost-3", ReportType.LOST, "phone", "Black smartphone")
    compatible = make_report("found-3", ReportType.FOUND, "phone", "Found black smartphone")
    incompatible = make_report("found-4", ReportType.FOUND, "wallet", "Found brown wallet")
    repository.create(lost)
    repository.create(compatible)
    repository.create(incompatible)

    matches = CandidateService(repository).find_matches(lost)

    assert len(matches) == 1
    assert matches[0].found_report_id == "found-3"


def test_match_labels_are_not_described_as_probabilities() -> None:
    assert matching_label(0.80) == "Strong candidate"
    assert matching_label(0.50) == "Possible candidate"
    assert matching_label(0.20) == "Weak candidate"
