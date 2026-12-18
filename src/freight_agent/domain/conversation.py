from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssistantQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=1800)
    language: Literal["en", "ru", "az"] = "en"
    context: str = Field(default="", max_length=120)
    page: str = Field(default="", max_length=150)
