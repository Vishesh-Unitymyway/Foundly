from app.ai.agents.report_understanding import ReportUnderstandingOutput
from app.ai.providers.deterministic_report_provider import DeterministicReportUnderstandingProvider
from app.ai.providers.report_understanding_provider import ReportUnderstandingProvider


class ReportUnderstandingService:
    def __init__(
        self,
        provider: ReportUnderstandingProvider | None = None,
        max_retries: int = 1,
    ) -> None:
        self._provider = provider or DeterministicReportUnderstandingProvider()
        self._fallback = DeterministicReportUnderstandingProvider()
        self._max_retries = max(0, min(max_retries, 2))

    def understand(self, public_description: str) -> ReportUnderstandingOutput:
        last_error: Exception | None = None
        for _attempt in range(self._max_retries + 1):
            try:
                return self._provider.understand(public_description)
            except Exception as error:
                last_error = error

        if last_error is not None:
            return self._fallback.understand(public_description)
        return self._fallback.understand(public_description)
