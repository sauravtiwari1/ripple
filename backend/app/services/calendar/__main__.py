"""Refresh the campus calendar now: python -m app.services.calendar"""

from app.services.calendar import FEED_URL, refresh

data = refresh()
print(f"Campus calendar: {data['count']} upcoming events from {FEED_URL}")
