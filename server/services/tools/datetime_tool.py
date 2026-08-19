"""Deterministic time/date tool: timezone conversions, date math,
'how many days until X', 'what date is next Monday'."""

import re
from datetime import date, datetime, timedelta
from typing import Dict, Any, Optional
from zoneinfo import ZoneInfo

from services.tools import Tool


class DateTimeTool(Tool):
    """Answer time-zone, date-math and countdown questions exactly."""

    name = "datetime"
    description = (
        "Current time/date in a timezone, timezone conversions, day "
        "countdowns ('days until X'), and date arithmetic."
    )

    PLACES = {
        "tokyo": "Asia/Tokyo", "japan": "Asia/Tokyo",
        "new york": "America/New_York", "nyc": "America/New_York", "ny": "America/New_York",
        "london": "Europe/London", "uk": "Europe/London", "england": "Europe/London",
        "india": "Asia/Kolkata", "ist": "Asia/Kolkata", "kolkata": "Asia/Kolkata",
        "dubai": "Asia/Dubai", "uae": "Asia/Dubai",
        "singapore": "Asia/Singapore",
        "sydney": "Australia/Sydney", "australia": "Australia/Sydney",
        "berlin": "Europe/Berlin", "germany": "Europe/Berlin",
        "paris": "Europe/Paris", "france": "Europe/Paris",
        "los angeles": "America/Los_Angeles", "la": "America/Los_Angeles", "california": "America/Los_Angeles",
        "chicago": "America/Chicago",
        "san francisco": "America/Los_Angeles", "sf": "America/Los_Angeles",
        "hong kong": "Asia/Hong_Kong",
        "moscow": "Europe/Moscow", "russia": "Europe/Moscow",
        "seoul": "Asia/Seoul", "south korea": "Asia/Seoul",
        "mumbai": "Asia/Kolkata",
    }

    MONTHS = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    WEEKDAYS = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }
    HAPPY_DAYS = {
        "christmas": (12, 25), "new year": (1, 1), "new year's": (1, 1),
        "new year's day": (1, 1), "independence day": (8, 15),
        "republic day": (1, 26), "diwali": (11, 8),
    }

    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The time/date question"}
            },
            "required": ["query"],
        }

    @classmethod
    def _parse_date(cls, text: str, today: date) -> Optional[date]:
        """Parse 'august 19 2026' / 'august 19, 2026' / '19 august 2026' /
        'christmas' / 'next monday' into a date."""
        t = text.strip().lower()
        m = re.search(
            r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", t
        )
        if m:
            month = cls.MONTHS.get(m.group(1)[:3])
            if month:
                try:
                    return date(int(m.group(3)), month, int(m.group(2)))
                except ValueError:
                    return None
        m = re.search(
            r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+),?\s+(20\d{2})", t
        )
        if m:
            month = cls.MONTHS.get(m.group(2)[:3])
            if month:
                try:
                    return date(int(m.group(3)), month, int(m.group(1)))
                except ValueError:
                    return None
        for name, (month, day) in cls.HAPPY_DAYS.items():
            if name in t:
                try:
                    when = date(today.year, month, day)
                except ValueError:
                    return None
                return when if when >= today else date(today.year + 1, month, day)
        for name, wd in cls.WEEKDAYS.items():
            if re.search(rf"next\s+{name}\b", t):
                delta = (wd - today.weekday()) % 7
                if delta == 0:
                    delta = 7
                return today + timedelta(days=delta)
        return None

    @classmethod
    def _resolve_zone(cls, text: str) -> Optional[str]:
        """Resolve a place name / abbreviation to an IANA timezone."""
        t = text.strip().lower()
        for name, zone in cls.PLACES.items():
            if name in t:
                return zone
        return None

    @classmethod
    def _parse_clock_time(cls, text: str) -> Optional[tuple]:
        """Parse '9 pm', '09:30', '9:30 am' into (hour, minute)."""
        m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text)
        if not m:
            return None
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        meridiem = m.group(3)
        if meridiem and meridiem.lower() == "pm" and hour != 12:
            hour += 12
        if meridiem and meridiem.lower() == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            return None
        return (hour, minute)

    def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the datetime tool."""
        query = (arguments.get("query") or "").strip()
        if not query:
            return {"error": "no query provided"}
        today = date.today()
        now = datetime.now(ZoneInfo("UTC"))
        q = query.lower()

        # Current time / date in a place
        if re.search(r"\b(time|date)\b.*\bin\b", q) or "current time" in q or "time in" in q:
            zone = self._resolve_zone(q)
            if zone:
                local = now.astimezone(ZoneInfo(zone))
                clock = (
                    f"{int(local.strftime('%I'))}:{local.strftime('%M')} "
                    f"{local.strftime('%p')}"
                )
                return {
                    "zone": zone,
                    "local_time": local.strftime("%H:%M"),
                    "local_date": local.strftime("%B %d, %Y"),
                    "utc_offset": local.strftime("%z"),
                    "answer": (
                        f"The current time in {zone.split('/')[-1].replace('_', ' ')} "
                        f"is {clock} on "
                        f"{local.strftime('%B %d, %Y')} (UTC{local.strftime('%z')})."
                    ),
                    "note": (
                        "exact current time (tool-computed, not LLM-guessed)"
                    ),
                }
            return {"error": f"could not map '{query}' to a known timezone"}

        # Timezone conversion: 'convert 9 pm ist to new york'
        conv = re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*([a-z ]+?)\s*(?:to|in)\s*([a-z ]+?)\s*$", q)
        if conv and ("convert" in q or "to" in q):
            from_zone = self._resolve_zone(conv.group(2))
            to_zone = self._resolve_zone(conv.group(3))
            parsed = self._parse_clock_time(conv.group(1))
            if from_zone and to_zone and parsed:
                hour, minute = parsed
                base = datetime(today.year, today.month, today.day, hour, minute,
                                tzinfo=ZoneInfo(from_zone))
                converted = base.astimezone(ZoneInfo(to_zone))
                clock = (
                    f"{int(converted.strftime('%I'))}:{converted.strftime('%M')} "
                    f"{converted.strftime('%p')}"
                )
                from_label = from_zone.split("/")[-1].replace("_", " ")
                to_label = to_zone.split("/")[-1].replace("_", " ")
                return {
                    "from_zone": from_zone,
                    "to_zone": to_zone,
                    "converted_time": converted.strftime("%I:%M %p"),
                    "converted_date": converted.strftime("%B %d, %Y"),
                    "utc_offset": converted.strftime("%z"),
                    "answer": (
                        f"{parsed[0]}:{parsed[1]:02d} {from_label} converts to "
                        f"{clock} in {to_label} on "
                        f"{converted.strftime('%B %d, %Y')} (UTC{converted.strftime('%z')})."
                    ),
                    "note": "exact timezone conversion (tool-computed)",
                }
            if not from_zone:
                return {"error": f"could not map '{conv.group(2)}' to a known timezone"}
            if not to_zone:
                return {"error": f"could not map '{conv.group(3)}' to a known timezone"}

        # Days until / from now / between
        if "days until" in q or "days from" in q or "days between" in q or "how many days" in q:
            m = re.search(r"days (?:until|before)\s+(.+)", q)
            if m:
                target = self._parse_date(m.group(1), today)
                if target:
                    days = (target - today).days
                    label = m.group(1).strip().title()
                    return {
                        "days": days,
                        "from": today.isoformat(),
                        "to": target.isoformat(),
                        "answer": (
                            f"There are {days} days until {label} "
                            f"({target.strftime('%B %d, %Y')})."
                        ),
                        "note": "exact calendar-day count (tool-computed)",
                    }
            m = re.search(r"(\d+)\s+days?\s+from\s+now", q)
            if m:
                result = today + timedelta(days=int(m.group(1)))
                return {
                    "date": result.isoformat(),
                    "weekday": result.strftime("%A"),
                    "answer": (
                        f"{int(m.group(1))} days from now is "
                        f"{result.strftime('%A, %B %d, %Y')}."
                    ),
                    "note": "exact date (tool-computed)",
                }
            m = re.search(r"days (?:from|between)\s+([a-z0-9 ,]+?)\s+(?:to|and)\s+([a-z0-9 ,]+?)\s*$", q)
            if m:
                start = self._parse_date(m.group(1), today)
                end = self._parse_date(m.group(2), today)
                if start and end:
                    days = abs((end - start).days)
                    return {
                        "days": days,
                        "from": start.isoformat(),
                        "to": end.isoformat(),
                        "answer": (
                            f"There are {days} days between "
                            f"{start.strftime('%B %d, %Y')} and "
                            f"{end.strftime('%B %d, %Y')}."
                        ),
                        "note": "exact calendar-day count (tool-computed)",
                    }
            return {"error": f"could not parse the target date from '{query}'"}

        # Next weekday / date arithmetic
        if "next" in q and any(w in q for w in self.WEEKDAYS):
            when = self._parse_date(q, today)
            if when:
                return {
                    "date": when.isoformat(),
                    "weekday": when.strftime("%A"),
                    "answer": (
                        f"The next {when.strftime('%A')} is "
                        f"{when.strftime('%A, %B %d, %Y')}."
                    ),
                    "note": "exact date (tool-computed)",
                }
        m = re.search(r"add\s+(\d+)\s+days?\s+to\s+(.+)", q)
        if m:
            when = self._parse_date(m.group(2), today)
            if when:
                result = when + timedelta(days=int(m.group(1)))
                return {
                    "date": result.isoformat(),
                    "weekday": result.strftime("%A"),
                    "answer": (
                        f"{when.strftime('%B %d, %Y')} plus {int(m.group(1))} days "
                        f"is {result.strftime('%A, %B %d, %Y')}."
                    ),
                    "note": "exact date (tool-computed)",
                }
        m = re.search(r"(\d+)\s+days?\s+from\s+now", q)
        if m:
            result = today + timedelta(days=int(m.group(1)))
            return {
                "date": result.isoformat(),
                "weekday": result.strftime("%A"),
                "answer": (
                    f"{int(m.group(1))} days from now is "
                    f"{result.strftime('%A, %B %d, %Y')}."
                ),
                "note": "exact date (tool-computed)",
            }

        return {"error": f"could not understand the time/date query: '{query}'"}