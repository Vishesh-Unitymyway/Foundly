class FoundlyError(Exception):
    code = "FOUNDLY_ERROR"
    message = "An unexpected application error occurred."
    status_code = 400


class InvalidStateTransitionError(FoundlyError):
    code = "INVALID_STATUS_TRANSITION"

    def __init__(self, previous_status: str, new_status: str) -> None:
        super().__init__(
            f"Status transition from {previous_status} to {new_status} is not allowed."
        )
        self.message = str(self)


class ReportNotFoundError(FoundlyError):
    code = "REPORT_NOT_FOUND"
    message = "The requested report was not found."
    status_code = 404


class ReportAccessDeniedError(FoundlyError):
    code = "REPORT_ACCESS_DENIED"
    message = "You do not have permission to access this report."
    status_code = 403


class DuplicateReportError(FoundlyError):
    code = "DUPLICATE_REPORT"
    message = "A report with this idempotency key already exists."
    status_code = 409


class AuthenticationRequiredError(FoundlyError):
    code = "AUTHENTICATION_REQUIRED"
    message = "A valid authenticated session is required."
    status_code = 401


class AdminAccessRequiredError(FoundlyError):
    code = "ADMIN_ACCESS_REQUIRED"
    message = "Venue administrator access is required."
    status_code = 403


class ClaimNotFoundError(FoundlyError):
    code = "CLAIM_NOT_FOUND"
    message = "The requested claim was not found."
    status_code = 404


class ClaimConflictError(FoundlyError):
    code = "CLAIM_CONFLICT"
    message = "The found item is already reserved or this claim cannot be approved."
    status_code = 409


class CustodyNotConfirmedError(FoundlyError):
    code = "CUSTODY_NOT_CONFIRMED"
    message = "The found item must be confirmed in physical custody before handover."
    status_code = 409


class HandoverInvalidError(FoundlyError):
    code = "HANDOVER_CODE_INVALID"
    message = "The handover code is invalid or cannot be used."
    status_code = 400


class HandoverExpiredError(FoundlyError):
    code = "HANDOVER_CODE_EXPIRED"
    message = "The handover code has expired."
    status_code = 410


class HandoverLimitError(FoundlyError):
    code = "HANDOVER_ATTEMPT_LIMIT"
    message = "The handover attempt limit has been reached."
    status_code = 429
