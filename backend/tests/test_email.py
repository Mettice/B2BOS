from app.schemas.email import IncomingEmail
from datetime import datetime

email= IncomingEmail(
    account_id="1",
    message_id="123",
    folder_id="1",
    thread_id="6754",
    sender="buyer@example.com",
    subject="Beverage Inquiry",
    body="i am interested in 5 containers of redbull",
    received_at=datetime.now()
)

print(email)
print("\nEmail validation successful!")

