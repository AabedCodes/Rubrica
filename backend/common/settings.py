"""Limits that protect the service from floods and runaway cost (E9; C10; T-25, T-26).

Starting values. The counters live in the web process's memory and reset when it restarts.
The daily token budget is in the database (course_budgets.daily_limit, migration 0017), so a
restart can't reset it and an agent can't raise it.
"""

AGENT_MESSAGES_PER_MINUTE = 10  # per user, chat and instructor agent counted separately
AGENT_MESSAGES_PER_DAY = 200
UPLOADS_PER_HOUR = 20  # per user, submissions and course material together
UPLOADS_AT_ONCE = 4  # they wait in web's /tmp, which holds 64 MB

MAX_BODY_BYTES = 1_000_000  # any other request
MAX_UPLOAD_BODY_BYTES = 10_500_000  # a 10 MB file plus the form around it

TURN_TOKENS = 40_000  # what one chat or instructor-agent turn may use
