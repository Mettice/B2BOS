from pydantic import BaseModel


class ExtractedFact(BaseModel):
    category: str
    subject: str
    field: str
    value: str
    status: str
    message_id: str
    evidence: str


class LLMExtraction(BaseModel):
    facts: list[ExtractedFact]