"""Live weather service using Open-Meteo (free, no API key)."""

import re
from datetime import datetime
from typing import Dict, Any


class WeatherService:
    """Fetch current weather conditions for a location via Open-Meteo."""

    GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

    WEATHER_CODES = {
        0: "Clear sky",
        1: "Mainly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Fog",
        48: "Depositing rime fog",
        51: "Light drizzle",
        53: "Moderate drizzle",
        55: "Dense drizzle",
        61: "Slight rain",
        63: "Moderate rain",
        65: "Heavy rain",
        66: "Light freezing rain",
        67: "Heavy freezing rain",
        71: "Slight snowfall",
        73: "Moderate snowfall",
        75: "Heavy snowfall",
        80: "Slight rain showers",
        81: "Moderate rain showers",
        82: "Violent rain showers",
        95: "Thunderstorm",
        96: "Thunderstorm with slight hail",
        99: "Thunderstorm with heavy hail",
    }

    WEATHER_EMOJIS = {
        0: "☀️", 1: "☀️", 2: "⛅", 3: "☁️",
        45: "🌫️", 48: "🌫️",
        51: "🌦️", 53: "🌦️", 55: "🌧️",
        61: "🌧️", 63: "🌧️", 65: "🌧️",
        66: "🌧️", 67: "🌧️",
        71: "🌨️", 73: "🌨️", 75: "❄️",
        80: "🌦️", 81: "🌧️", 82: "🌧️",
        95: "⛈️", 96: "⛈️", 99: "⛈️",
    }

    WEATHER_KEYWORDS = [
        "weather", "forecast", "temperature", "rain", "humid",
        "sunny", "cloudy", "storm", "windy", "°c", "degrees",
    ]

    # Vowel-stripped keywords catch typos like 'weathr' -> 'wthr'
    _STRIPPED_KEYWORDS = [
        kw for kw in (re.sub(r"[aeiou]", "", kw) for kw in WEATHER_KEYWORDS)
        if len(kw) >= 3
    ]

    # Common alternative names -> Open-Meteo index names
    LOCATION_ALIASES = {
        "trivandrum": "thiruvananthapuram",
        "calcutta": "kolkata",
        "bombay": "mumbai",
        "madras": "chennai",
        "bangalore": "bengaluru",
        "cochin": "kochi",
        "pondicherry": "puducherry",
    }

    # The 14 districts of Kerala (queried by district HQ name)
    KERALA_DISTRICTS = [
        "Thiruvananthapuram", "Kollam", "Pathanamthitta", "Alappuzha",
        "Kottayam", "Idukki", "Ernakulam", "Thrissur", "Palakkad",
        "Malappuram", "Kozhikode", "Wayanad", "Kannur", "Kasaragod",
    ]

    # Districts whose name is not geocodable -> their district HQ town
    KERALA_DISTRICT_ALIASES = {
        "Wayanad": "Kalpetta",
    }

    # Phrases indicating the user wants multiple places at once
    MULTI_LOCATION_MARKERS = [
        "all districts", "every district", "each district",
        "all cities", "each city", "all towns", "all locations",
        "all places", "every city",
    ]

    # 16-point compass rose; index = round(deg / 22.5) % 16
    COMPASS_POINTS = [
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    ]

    @classmethod
    def degrees_to_compass(cls, degrees: float) -> str:
        """Convert a meteorological wind direction (degrees, from which the
        wind blows) into a 16-point compass direction."""
        if degrees is None:
            return ""
        return cls.COMPASS_POINTS[int((degrees % 360) / 22.5) % 16]

    @classmethod
    def is_weather_query(cls, user_message: str) -> bool:
        """Detect if a message is asking about current weather.
        Tolerates typos ('weathr', 'forecst')."""
        content = user_message.lower()
        if any(kw in content for kw in cls.WEATHER_KEYWORDS):
            return True
        stripped = re.sub(r"[aeiou]", "", content)
        return any(skw in stripped for skw in cls._STRIPPED_KEYWORDS)

    @classmethod
    def extract_location(cls, user_message: str) -> str:
        """Extract a location name from a weather question.

        Tolerates typos in the leading phrase ('whas the weather in X'),
        capitalisation, and common city aliases (Trivandrum ->
        Thiruvananthapuram).
        """
        content = user_message.lower().strip("?.,!;:'\"")
        content = (
            content.replace("what's", "what is")
            .replace("whats", "what is")
            .replace("whas", "what is")
        )

        # Find the location after a weather phrase, anywhere in the text:
        #   "what is the weather in X" / "weather in X" / "forecast for X" / ...
        phrase_patterns = [
            r"(?:what is the weather|how is the weather|is the weather|"
            r"weather|forecast|temperature|rain)[^.]*?\b"
            r"(?:like in|in|at|for|of)\s+(.+)",
            # Location before the keyword: "kerala weather"
            r"^(.+?)\s+(?:weather|forecast|temperature)\s*$",
        ]
        for pattern in phrase_patterns:
            match = re.search(pattern, content)
            if match:
                content = match.group(1).strip()
                break

        # Remove a dangling preposition left behind
        for prep in ["in", "at", "for", "like"]:
            if content.startswith(prep + " ") or content == prep:
                content = content[len(prep):].strip()
                break

        # Remove trailing time words
        trailing = [
            "today", "tomorrow", "yesterday", "right now", "now", "currently",
            "please", "?", "like", "this week", "this weekend",
        ]
        for word in trailing:
            if content.endswith(" " + word):
                content = content[:-len(word) - 1].strip()
            elif content.endswith(word):
                content = content[:-len(word)].strip()

        content = content.strip(" ,;:.!?")

        # Apply common city aliases
        content = cls.LOCATION_ALIASES.get(content, content)

        if not content or content in ("the", "india"):
            content = "Kochi"

        return content.title() if len(content) > 2 else content

    @classmethod
    def _geocode(cls, location: str) -> Dict[str, Any]:
        """Resolve a location name to coordinates, preferring India."""
        import requests

        # Prefer the India variant of the location
        candidates = [f"{location}, India", location]
        for query in candidates:
            try:
                response = requests.get(
                    cls.GEOCODING_URL,
                    params={"name": query, "count": 10, "language": "en", "format": "json"},
                    timeout=10,
                )
                if response.status_code != 200:
                    continue
                results = response.json().get("results") or []
                if not results:
                    continue

                india_results = [res for res in results if "India" in (res.get("country") or "")]

                # Prefer a result whose state (admin1) matches the queried location
                location_lower = location.lower()
                for res in india_results:
                    if location_lower in ((res.get("admin1") or "").lower()):
                        return res
                # Otherwise the first India match
                if india_results:
                    return india_results[0]
                return results[0]
            except Exception:
                continue
        return {}

    @classmethod
    def get_weather(cls, location: str) -> Dict[str, Any]:
        """Fetch current weather for a location.

        Returns:
            dict with conditions summary, or {"error": ...}
        """
        import requests

        loc = cls._geocode(location)
        if not loc:
            return {"error": f"Could not find location: {location}"}

        try:
            response = requests.get(
                cls.FORECAST_URL,
                params={
                    "latitude": loc["latitude"],
                    "longitude": loc["longitude"],
                    "current": (
                        "temperature_2m,relative_humidity_2m,precipitation,"
                        "wind_speed_10m,wind_direction_10m,weather_code"
                    ),
                },
                timeout=10,
            )
            if response.status_code != 200:
                return {"error": f"Weather API returned status {response.status_code}"}

            data = response.json()
            current = data.get("current") or {}
            code = current.get("weather_code", 0)

            place = loc.get("name", location)
            admin1 = loc.get("admin1")
            if admin1 and admin1.lower() != place.lower():
                place = f"{place}, {admin1}"
            country = loc.get("country", "")

            # Convert the observed (UTC) time to the location's local time
            local_timezone = loc.get("timezone")
            local_time = None
            local_date = ""
            tz_name = local_timezone
            if local_timezone:
                try:
                    from zoneinfo import ZoneInfo

                    observed = datetime.fromisoformat(current.get("time", "").replace("Z", "+00:00"))
                    if observed.tzinfo is None:
                        observed = observed.replace(tzinfo=ZoneInfo("UTC"))
                    local_time = observed.astimezone(ZoneInfo(local_timezone))
                    local_date = local_time.strftime("%A, %B %d, %Y")
                    tz_name = local_time.strftime("%Z") or local_timezone
                except Exception:
                    local_time = None

            return {
                "location": f"{place}, {country}".strip(", "),
                "condition": cls.WEATHER_CODES.get(code, "Unknown"),
                "weather_emoji": cls.WEATHER_EMOJIS.get(code, "🌡️"),
                "temperature_c": current.get("temperature_2m"),
                "humidity_percent": current.get("relative_humidity_2m"),
                "precipitation_mm": current.get("precipitation"),
                "wind_speed_kmh": current.get("wind_speed_10m"),
                "wind_direction": cls.degrees_to_compass(current.get("wind_direction_10m")),
                "observed_time": current.get("time", ""),
                "local_date": local_date,
                "observed_local": (
                    local_time.strftime("%I:%M %p %Z").lstrip("0")
                    if local_time
                    else ""
                ),
                "timezone": tz_name,
            }

        except Exception as e:
            return {"error": str(e)}

    @classmethod
    def is_multi_location_query(cls, user_message: str) -> bool:
        """Detect questions asking about several places at once
        (e.g. 'weather of all districts of Kerala'). Tolerates typos
        ('disctricts', 'weathr')."""
        import difflib

        content = user_message.lower()
        if any(marker in content for marker in cls.MULTI_LOCATION_MARKERS):
            return True

        # Fuzzy word matching: "all/every/each" + word close to a plural noun
        words = re.findall(r"[a-z]+", content)
        targets = (
            "district", "districts", "city", "cities", "town", "towns",
            "location", "locations", "place", "places", "state", "states",
        )
        for i, word in enumerate(words):
            for target in targets:
                ratio = difflib.SequenceMatcher(None, word, target).ratio()
                if ratio >= 0.83 and any(
                    quant in words[:i] for quant in ("all", "every", "each", "any")
                ):
                    return True
        return False

    @classmethod
    def get_weather_many(cls, locations, delay: float = 0.2) -> list:
        """Fetch weather for multiple locations with a small pause between
        requests. Failed locations are included with an 'error' key."""
        import time

        results = []
        for loc in locations:
            query_name = cls.KERALA_DISTRICT_ALIASES.get(loc, loc)
            weather = cls.get_weather(query_name)
            if weather.get("error"):
                # Transient network failures: retry once
                time.sleep(0.5)
                weather = cls.get_weather(query_name)
            if weather.get("error"):
                weather = {"location": loc, "error": weather["error"]}
            else:
                # Report the district name the user asked about
                weather["location"] = f"{loc}, Kerala, India"
            results.append(weather)
            if delay:
                time.sleep(delay)
        return results

    @classmethod
    def format_weather_many_for_ai(cls, weather_list: list) -> str:
        """Format a list of weather results into compact per-place lines."""
        lines = ["Weather for all 14 districts of Kerala (live, Open-Meteo):"]
        for w in weather_list:
            if w.get("error"):
                lines.append(f"- {w.get('location', '?')}: {w['error']}")
                continue
            emoji = w.get("weather_emoji", "")
            wind = w.get("wind_speed_kmh")
            wind_text = f"{wind} km/h from {w['wind_direction']}" if wind else "n/a"
            observed = w.get("observed_local") or "n/a"
            lines.append(
                f"- {w['location']}: {emoji} {w['condition']}, "
                f"{w['temperature_c']}°C, humidity {w['humidity_percent']}%, "
                f"wind {wind_text}, observed {observed}"
            )
        return "\n".join(lines)

    @classmethod
    def format_for_ai(cls, weather: Dict[str, Any]) -> str:
        """Format weather data into a compact emoji card for the AI context."""
        if weather.get("error"):
            return f"Weather lookup failed: {weather['error']}"
        if weather.get("temperature_c") is None:
            return "Weather data unavailable."

        lines = [f"📍 Location: {weather['location']}"]
        if weather.get("local_date"):
            lines.append(f"📅 Local date: {weather['local_date']}")

        emoji = weather.get("weather_emoji", "")
        lines.append(
            f"{emoji} Condition: {weather['condition']} "
            f"({weather['temperature_c']}°C)"
        )
        if weather.get("humidity_percent") is not None:
            lines.append(f"💧 Humidity: {weather['humidity_percent']}%")
        if weather.get("wind_speed_kmh") is not None:
            wind = f"💨 Wind: {weather['wind_speed_kmh']} km/h"
            if weather.get("wind_direction"):
                wind += f" from {weather['wind_direction']}"
            lines.append(wind)
        if weather.get("precipitation_mm"):
            lines.append(f"🌧️ Precipitation: {weather['precipitation_mm']} mm")
        if weather.get("observed_local"):
            lines.append(f"🕘 Observed: {weather['observed_local']}")
        lines.append("📡 Source: Open-Meteo (live)")

        return "\n".join(lines)