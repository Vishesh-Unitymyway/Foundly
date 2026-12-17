# FOUNDLY Ownership and Handover

## Claim Workflow

1. A member submits a claim for a found report.
2. An authorised venue administrator moves the claim to review.
3. Staff review private answers and evidence.
4. The found item must already be confirmed in custody.
5. Staff approve or reject the claim.
6. Approval atomically reserves the found item and rejects alternatives.
7. Staff initiate an expiring handover session.
8. Staff verify a one-time code at the physical desk.
9. Staff completes the handover and the found report becomes RETURNED.

## Security Boundaries

- Application role is never derived from a user-supplied frontend role.
- Only assigned venue administrators can review, confirm custody, or hand over.
- Private claim answers are not returned in public match or report responses.
- Handover codes are generated with cryptographic randomness.
- Only SHA-256 hashes are stored for handover-code verification.
- Expiry, wrong attempt limits, one-time use, and reuse prevention are enforced.
- Matching suggestions never establish ownership.

## Production Blocker

The current service uses an in-memory claim and handover repository, including
when the report backend is DynamoDB. Claim/session state can be lost when a
Lambda execution environment is recycled, and reservation/completion updates
are not atomic across the claim, session, and report records. Do not use this
workflow for production until durable storage, conditional transactions, and
concurrency tests are implemented and verified in an authorized AWS sandbox.
