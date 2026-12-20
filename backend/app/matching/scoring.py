from dataclasses import dataclass
from difflib import SequenceMatcher

from app.domain.entities.report import Report


@dataclass(frozen=True, slots=True)
class MatchingWeights:
    semantic: float = 0.30
    category: float = 0.15
    name: float = 0.15
    colour: float = 0.10
    brand: float = 0.10
    distinctive: float = 0.10
    time: float = 0.05
    location: float = 0.05


CATEGORY_SYNONYMS = {
    "muffler": {"muffler", "scarf", "shawl"},
    "scarf": {"muffler", "scarf", "shawl"},
    "earbuds": {"earbuds", "earphones"},
    "earphones": {"earbuds", "earphones"},
    "backpack": {"backpack", "bag"},
}


def _category_score(left: str, right: str) -> float:
    left = left.lower().strip()
    right = right.lower().strip()
    if left == right:
        return 1.0
    if right in CATEGORY_SYNONYMS.get(left, set()) or left in CATEGORY_SYNONYMS.get(right, set()):
        return 1.0
    return 0.0


def category_compatible(left: str, right: str) -> bool:
    return _category_score(left, right) == 1.0


def _colour_score(left: str | None, right: str | None) -> float | None:
    if not left or not right:
        return None
    if left == right:
        return 1.0
    dark_colours = {"black", "dark", "charcoal"}
    if left in dark_colours and right in dark_colours:
        return 0.7
    return 0.0


def _feature_score(
    left: tuple[str, ...], right: tuple[str, ...]
) -> tuple[float, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    if not left or not right:
        missing = ("distinctive features",)
        return 0.0, (), (), missing
    overlap = sum(
        1
        for feature in left
        if any(
            feature.lower() in candidate.lower() or candidate.lower() in feature.lower()
            for candidate in right
        )
    )
    ratio = overlap / max(len(left), len(right))
    conflicts = ()
    return ratio, (), conflicts, ()


def score_reports(
    source: Report,
    candidate: Report,
    weights: MatchingWeights | None = None,
    semantic_similarity: float | None = None,
) -> tuple[float, dict[str, float], list[str], list[str], list[str]]:
    weights = weights or MatchingWeights()
    signals: dict[str, tuple[float | None, float]] = {}

    if semantic_similarity is None:
        semantic_similarity = SequenceMatcher(
            None,
            source.normalised_attributes.canonical_description_en.lower(),
            candidate.normalised_attributes.canonical_description_en.lower(),
        ).ratio()
    signals["semantic"] = (max(0.0, min(1.0, semantic_similarity)), weights.semantic)

    category = _category_score(source.category, candidate.category)
    signals["category"] = (category if category >= 0 else None, weights.category)
    name_score = None
    if source.item_name and candidate.item_name:
        name_score = SequenceMatcher(
            None,
            source.item_name.casefold(),
            candidate.item_name.casefold(),
        ).ratio()
    signals["name"] = (name_score, weights.name)
    signals["colour"] = (
        _colour_score(
            source.normalised_attributes.approximate_colour,
            candidate.normalised_attributes.approximate_colour,
        ),
        weights.colour,
    )
    brand_score = None
    if source.normalised_attributes.brand and candidate.normalised_attributes.brand:
        brand_score = (
            1.0
            if source.normalised_attributes.brand.casefold()
            == candidate.normalised_attributes.brand.casefold()
            else 0.0
        )
    signals["brand"] = (brand_score, weights.brand)

    feature_score, reasons, conflicts, missing = _feature_score(
        source.normalised_attributes.distinctive_features,
        candidate.normalised_attributes.distinctive_features,
    )
    signals["distinctive"] = (
        feature_score
        if source.normalised_attributes.distinctive_features
        or candidate.normalised_attributes.distinctive_features
        else None,
        weights.distinctive,
    )

    location_left = source.location_zone
    location_right = candidate.location_zone
    location_score = None
    if location_left and location_right:
        location_score = 1.0 if location_left.lower() == location_right.lower() else 0.5
    signals["location"] = (location_score, weights.location)

    time_score = None
    if source.item_date and candidate.item_date:
        lost = source if source.report_type.value == "LOST" else candidate
        found = candidate if source.report_type.value == "LOST" else source
        day_delta = (found.item_date - lost.item_date).days
        time_score = max(0.0, 1.0 - day_delta / 30) if day_delta >= 0 else 0.0
        if day_delta < 0:
            conflicts = (*conflicts, "reported dates are out of sequence")
    elif source.reported_time_range and candidate.reported_time_range:
        time_score = 1.0 if source.reported_time_range == candidate.reported_time_range else 0.5
    signals["time"] = (time_score, weights.time)

    available = [(value, weight) for value, weight in signals.values() if value is not None]
    available_weight = sum(weight for _, weight in available)
    score = (
        sum(value * weight for value, weight in available) / available_weight
        if available_weight
        else 0.0
    )

    breakdown = {name: value if value is not None else 0.0 for name, (value, _) in signals.items()}

    matching_reasons = []
    if category == 1.0:
        matching_reasons.append("compatible category")
    if breakdown["colour"] == 1.0:
        matching_reasons.append("matching colour")
    if breakdown["name"] >= 0.8:
        matching_reasons.append("similar item name")
    if breakdown["brand"] == 1.0:
        matching_reasons.append("matching brand or model")
    if breakdown["distinctive"] > 0:
        matching_reasons.append("matching distinctive attributes")
    if location_score == 1.0:
        matching_reasons.append("matching location")
    if (
        source.normalised_attributes.approximate_colour
        and candidate.normalised_attributes.approximate_colour
    ):
        if breakdown["colour"] == 0.0:
            conflicts = [*conflicts, "reported colours differ"]
    if source.normalised_attributes.brand and candidate.normalised_attributes.brand:
        if breakdown["brand"] == 0.0:
            conflicts = [*conflicts, "reported brands differ"]

    return score, breakdown, matching_reasons, list(conflicts), list(missing)
