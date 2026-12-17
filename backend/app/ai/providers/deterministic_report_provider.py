import re

from app.ai.agents.report_understanding import ReportUnderstandingOutput

CATEGORY_HINTS = {
    "backpack": ("backpack", "bag"),
    "wallet": ("wallet", "purse"),
    "phone": ("phone", "smartphone", "mobile"),
    "laptop": ("laptop", "computer"),
    "key": ("key", "keys"),
    "watch": ("watch", "smartwatch"),
    "scarf": ("scarf", "muffler"),
    "earbuds": ("earbuds", "earphones"),
}

COLOURS = (
    "black",
    "white",
    "red",
    "blue",
    "green",
    "yellow",
    "orange",
    "purple",
    "pink",
    "brown",
    "grey",
    "gray",
    "maroon",
    "silver",
)

HINGLISH_HINTS = (
    "mera",
    "mere",
    "mujhe",
    "ke paas",
    "kho gaya",
    "tha",
    "tha.",
    "usme",
    "laga",
)


class DeterministicReportUnderstandingProvider:
    def understand(self, public_description: str) -> ReportUnderstandingOutput:
        text = public_description.strip()
        lower = text.lower()

        category = "unknown"
        for candidate, hints in CATEGORY_HINTS.items():
            if any(re.search(rf"\b{re.escape(hint)}\b", lower) for hint in hints):
                category = candidate
                break

        color = next(
            (
                candidate
                for candidate in COLOURS
                if re.search(rf"\b{re.escape(candidate)}\b", lower)
            ),
            None,
        )

        distinctive_features: list[str] = []
        feature_match = re.search(
            r"\b(?:with|having|and)\s+([a-z0-9][a-z0-9 ,/-]{2,80})",
            lower,
        )
        if feature_match:
            feature = feature_match.group(1).strip().rstrip(".")
            if feature:
                distinctive_features = [feature]

        language = "Unknown"
        devanagari = bool(re.search(r"[ऀ-\u097f]", text))
        latin = bool(re.search(r"[A-Za-z]", text))
        if devanagari and latin:
            language = "Hinglish"
        elif devanagari:
            language = "Hindi"
        elif latin and any(hint in lower for hint in HINGLISH_HINTS):
            language = "Hinglish"
        elif latin:
            language = "English"

        location_hint = None
        for location in ("canteen", "library", "auditorium", "food court", "main stage"):
            if location in lower:
                location_hint = location
                break

        uncertainties = []
        if category == "unknown":
            uncertainties.append("category")
        if color is None:
            uncertainties.append("color")
        if not distinctive_features:
            uncertainties.append("distinctive_features")

        return ReportUnderstandingOutput(
            language=language,
            category=category,
            canonical_description_en=text,
            color=color,
            distinctive_features=distinctive_features,
            location_hint=location_hint,
            uncertainties=uncertainties,
        )
