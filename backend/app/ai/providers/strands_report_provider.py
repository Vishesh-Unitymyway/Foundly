from app.ai.agents.report_understanding import ReportUnderstandingOutput
from app.ai.prompts.report_understanding import (
    REPORT_UNDERSTANDING_SYSTEM_PROMPT,
    build_report_understanding_prompt,
)


class StrandsReportUnderstandingProvider:
    def __init__(self, model_id: str | None = None, region_name: str | None = None) -> None:
        self.model_id = model_id
        self.region_name = region_name

    def understand(self, public_description: str) -> ReportUnderstandingOutput:
        try:
            from strands import Agent
            from strands.models import BedrockModel
            from strands.types.exceptions import StructuredOutputException

            model = None
            if self.model_id:
                model = BedrockModel(
                    model_id=self.model_id,
                    region_name=self.region_name,
                )
            agent = Agent(
                model=model,
                callback_handler=None,
                system_prompt=REPORT_UNDERSTANDING_SYSTEM_PROMPT,
            )
            result = agent(
                build_report_understanding_prompt(public_description),
                structured_output_model=ReportUnderstandingOutput,
            )
            return result.structured_output
        except StructuredOutputException as error:
            raise InvalidReportUnderstandingError(
                "Strands returned invalid structured output"
            ) from error
        except Exception as error:
            raise ReportUnderstandingUnavailableError(
                "Report understanding provider failed"
            ) from error


class InvalidReportUnderstandingError(RuntimeError):
    pass


class ReportUnderstandingUnavailableError(RuntimeError):
    pass
