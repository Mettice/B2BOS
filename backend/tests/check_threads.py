import sqlite3
from collections import Counter

import app.core.config
from app.services.message_direction import identify_message_direction

db = sqlite3.connect("b2bos.db")
rows = db.execute(
    "SELECT message_id, thread_id, sender, recipient FROM emails"
).fetchall()

message_ids = {row[0] for row in rows}
sizes = Counter(row[1] for row in rows if row[1])

print("Emails without a thread:", Counter(
    identify_message_direction(row[2], row[3])["direction"]
    for row in rows if not row[1]
))
print("Emails per thread:", sorted(sizes.values(), reverse=True))
print("Threads named after a saved message:",
      sum(thread in message_ids for thread in sizes), "of", len(sizes))