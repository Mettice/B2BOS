from datetime import datetime
from pydantic import BaseModel, EmailStr


class IncomingEmail(BaseModel):
    account_id: str
    message_id: str
    folder_id: str
    thread_id: str | None = None

    sender: EmailStr
    recipient: str | None = None
    subject: str
    body: str

    received_at: datetime | None = None