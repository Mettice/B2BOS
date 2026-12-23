from pydantic import BaseModel, Field


class AssistantAnswer(BaseModel):
    answer: str = Field(
        description="What you say to the person, short, in their language"
    )
    reply_changed: bool = Field(
        description="True only when you changed the reply"
    )
    new_reply: str = Field(
        description="The complete changed reply, or empty when unchanged"
    )
