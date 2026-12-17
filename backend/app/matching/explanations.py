POSSIBLE_MATCH_THRESHOLD = 0.45


def matching_label(score: float) -> str:
    if score >= 0.75:
        return "Strong candidate"
    if score >= POSSIBLE_MATCH_THRESHOLD:
        return "Possible candidate"
    return "Weak candidate"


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
