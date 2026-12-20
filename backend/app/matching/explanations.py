POSSIBLE_MATCH_THRESHOLD = 0.45


def matching_label(score: float) -> str:
    if score >= 0.75:
        return "HIGH POTENTIAL"
    if score >= POSSIBLE_MATCH_THRESHOLD:
        return "MODERATE POTENTIAL"
    return "LOW POTENTIAL"


def build_explanation(
    score: float,
    reasons: list[str],
    conflicts: list[str],
    missing: list[str],
) -> str:
    parts = [f"{matching_label(score)}."]
    if reasons:
        parts.append("Matches: " + ", ".join(reasons) + ".")
    if conflicts:
        parts.append("Contradictions: " + ", ".join(conflicts) + ".")
    if missing:
        parts.append("Missing: " + ", ".join(missing) + ".")
    return " ".join(parts)


def suggested_next_action(score: float, conflicts: list[str]) -> str:
    if conflicts:
        return "Review conflicting details before contacting the other reporter."
    if score >= 0.75:
        return "Review the public details and submit a private ownership claim if appropriate."
    return "Compare the available details and add more information if you can."
