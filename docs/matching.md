# Foundly Matching Engine

The matching engine is an advisory candidate-ranking module. It does not
establish ownership or authorize claims or handover.

## Candidate retrieval

For a LOST report, compatible active FOUND reports are retrieved from the same
venue. For a FOUND report, compatible active LOST reports are retrieved from
the same venue. Category-compatible candidates are filtered before ranking.

## Configurable weights

- Semantic similarity: 40%
- Category compatibility: 15%
- Colour similarity: 15%
- Distinctive features: 15%
- Time compatibility: 7.5%
- Location compatibility: 7.5%

Missing values are excluded and available weights are normalized by the engine.

## Matching methods

The MVP uses a deterministic fallback embedding provider for local operation.
This must not be reported as AI-based semantic matching. A Bedrock provider
interface can replace it without changing the scoring engine.

## Output

Candidates include a ranking score, reasons, conflicts, missing information,
method, and understandable label. The API never exposes private report attributes
or private identifying claim evidence.

When a second report is created, the resulting match is available from either
report's detail endpoint. The signed-in user's notification endpoint lists
possible-or-strong matches (score at least 45%) for active reports. Notification
counts are refreshed while the app is open; they are not an unread/read ledger.
The report owner can review the counterpart's public details and submit a claim
for a found item. Authorized venue staff review the private claim details,
confirm physical custody, and arrange a supervised pickup through the venue.
