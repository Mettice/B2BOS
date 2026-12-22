from pydantic import BaseModel


class ConversationUnderstanding(BaseModel):
    overall_intent: str
    latest_message_intent: str
    conversation_summary: str
    current_stage: str

    customer_requirements: list[str]
    company_offers: list[str]
    agreed_terms: list[str]

    latest_changes: list[str]
    outstanding_questions: list[str]
    information_to_verify: list[str]

    requires_response: bool
    recommended_next_action: str