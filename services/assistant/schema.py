"""The answer format the model must follow, and its validation."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=2000)
    sources: list[str]
    confidence: Literal["high", "medium", "low"]

    @field_validator("sources")
    @classmethod
    def sources_were_given(cls, sources, info: ValidationInfo):
        """A source must be the ID of a record we put in the context, so citations cannot be invented."""
        unknown = [s for s in sources if s not in info.context["record_ids"]]
        if unknown:
            raise ValueError(f"unknown source ids: {unknown}")
        return sources


FALLBACK = Answer.model_construct(
    answer="Sorry, I could not prepare a reliable answer to that. Please contact the client service team.",
    sources=[], confidence="low")
