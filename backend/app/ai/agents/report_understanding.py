from typing import Literal

from pydantic import BaseModel, Field


class ReportUnderstandingOutput(BaseModel):
    language: Literal["English", "Hindi", "Hinglish", "Gujarati", "Unknown"] = "Unknown"
    category: str = Field(min_length=1, max_length=64)
    canonical_description_en: str = Field(min_length=1, max_length=2000)
    color: str | None = Field(default=None, max_length=64)
    distinctive_features: list[str] = Field(default_factory=list, max_length=20)
    location_hint: str | None = Field(default=None, max_length=128)
    uncertainties: list[str] = Field(default_factory=list, max_length=20)
