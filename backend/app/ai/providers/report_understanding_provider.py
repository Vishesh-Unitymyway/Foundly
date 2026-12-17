from typing import Protocol

from app.ai.agents.report_understanding import ReportUnderstandingOutput


class ReportUnderstandingProvider(Protocol):
    def understand(self, public_description: str) -> ReportUnderstandingOutput: ...
