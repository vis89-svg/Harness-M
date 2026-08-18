"""Web search service for retrieving current information."""

import re
import time
from datetime import date, datetime, timedelta
from typing import Dict, List, Any, Optional

from services.intents.detector import check_search_intent


class WebSearchService:
    """Service for performing web searches and integrating results into AI context."""

    # DuckDuckGo HTML search via ddgs (no API key required)
    DEFAULT_MAX_RESULTS = 5
    RATE_LIMIT_DELAY = 0.5  # seconds between requests

    # Stale results (older than this many days) are dropped for time-sensitive queries
    DEFAULT_FRESHNESS_DAYS = 7

    MONTHS = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }

    @classmethod
    def needs_search(cls, user_message: str) -> Dict[str, Any]:
        """
        Check if a message requires web search.

        Args:
            user_message: The user's message

        Returns:
            dict from check_search_intent
        """
        return check_search_intent(user_message)

    @classmethod
    def anchor_query_with_date(cls, query: str) -> str:
        """Append the current date to a time-sensitive query so search
        engines rank fresher pages (e.g. 'kerala weather august 18 2026')."""
        today = date.today()
        month = today.strftime("%B").lower()
        return f"{query} {month} {today.day} {today.year}".strip()

    @classmethod
    def expand_relative_time(cls, query: str) -> str:
        """Replace relative time words with concrete dates so the search
        targets the right period: 'next month' -> 'september 2026',
        'tomorrow' -> 'august 19 2026', 'next week' -> 'week of august 24 2026'."""
        from datetime import timedelta
        from calendar import month_name

        today = date.today()
        lower = query.lower()

        if "next month" in lower:
            year = today.year + (1 if today.month == 12 else 0)
            month_num = (today.month % 12) + 1
            month_str = month_name[month_num].lower()
            return lower.replace("next month", f"{month_str} {year}")

        if "tomorrow" in lower:
            d = today + timedelta(days=1)
            return lower.replace(
                "tomorrow",
                f"{month_name[d.month].lower()} {d.day} {d.year}",
            )

        if "next week" in lower:
            d = today + timedelta(days=7)
            return lower.replace(
                "next week",
                f"week of {month_name[d.month].lower()} {d.day} {d.year}",
            )

        return query

    @classmethod
    def extract_requested_period(cls, query: str) -> Optional[Dict[str, Any]]:
        """Extract a concrete requested time period from a search query.

        Returns a dict describing the period ('month'/'week'/'date'), or None
        when the query does not target a specific today-or-future period.
        Past dates are ignored so historical queries are never filtered."""
        today = date.today()
        text = query.lower()

        # Defensive: 'next month' should already be expanded, but handle it
        if "next month" in text:
            year = today.year + (1 if today.month == 12 else 0)
            month_num = (today.month % 12) + 1
            return {"kind": "month", "month": month_num, "year": year}

        # 'week of august 24 2026'
        week = re.search(r"week of\s+([a-z]+)\s+(\d{1,2}),?\s+(20\d{2})", text)
        if week:
            month = cls.MONTHS.get(week.group(1)[:3])
            if month:
                try:
                    start = date(int(week.group(3)), month, int(week.group(2)))
                except ValueError:
                    start = None
                if start and start >= today:
                    return {"kind": "week", "start": start, "end": start + timedelta(days=6)}

        # Day range with explicit separator: 'august 19 and 21' / 'august 19-21'
        day_range = re.search(
            r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s*"
            r"(?:and|to|-)\s*(\d{1,2})(?:st|nd|rd|th)?",
            text,
        )
        if day_range:
            month = cls.MONTHS.get(day_range.group(1)[:3])
            if month:
                try:
                    start = date(today.year, month, int(day_range.group(2)))
                    end = date(today.year, month, int(day_range.group(3)))
                except ValueError:
                    start = end = None
                if start and end and end >= start >= today:
                    return {"kind": "range", "start": start, "end": end}

        # Stripped form after query cleaning removed the separator:
        # 'between aug 19 21' (the last number must not run into a year)
        day_range = re.search(
            r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\s+(\d{1,2})(?!\d)",
            text,
        )
        if day_range:
            month = cls.MONTHS.get(day_range.group(1)[:3])
            if month:
                try:
                    start = date(today.year, month, int(day_range.group(2)))
                    end = date(today.year, month, int(day_range.group(3)))
                except ValueError:
                    start = end = None
                if start and end and end >= start >= today:
                    return {"kind": "range", "start": start, "end": end}

        # Month + day + year: 'august 19 2026' / 'august 19, 2026'
        full_date = re.search(
            r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", text
        )
        if full_date:
            month = cls.MONTHS.get(full_date.group(1)[:3])
            if month:
                try:
                    d = date(int(full_date.group(3)), month, int(full_date.group(2)))
                except ValueError:
                    d = None
                if d and d >= today:
                    return {"kind": "date", "date": d}

        # Bare month + year: 'september 2026'
        month_year = re.search(r"([a-z]+)\s+(20\d{2})", text)
        if month_year:
            month = cls.MONTHS.get(month_year.group(1)[:3])
            if month:
                year = int(month_year.group(2))
                if (year, month) >= (today.year, today.month):
                    return {"kind": "month", "month": month, "year": year}

        return None

    @classmethod
    def period_label(cls, period: Dict[str, Any]) -> str:
        """Human-readable label for a requested period, e.g. 'September 2026'."""
        from calendar import month_name

        if period["kind"] == "month":
            return f"{month_name[period['month']]} {period['year']}"
        if period["kind"] == "week":
            return f"the week of {month_name[period['start'].month]} {period['start'].day}"
        if period["kind"] == "range":
            return (
                f"{month_name[period['start'].month]} {period['start'].day}-"
                f"{period['end'].day}, {period['end'].year}"
            )
        return period["date"].strftime("%B %d, %Y")

    @classmethod
    def _date_in_period(cls, when: date, period: Dict[str, Any]) -> bool:
        if period["kind"] == "month":
            return when.year == period["year"] and when.month == period["month"]
        if period["kind"] in ("week", "range"):
            return period["start"] <= when <= period["end"]
        return when == period["date"]

    @classmethod
    def result_supports_period(cls, title: str, excerpt: str,
                               period: Dict[str, Any]) -> str:
        """Classify whether a result's text actually evidences the requested
        period: 'in-period', 'out-of-period', or 'undated'."""
        from calendar import month_name

        text = (title + " " + excerpt).lower()

        # 1) Explicit period word (e.g. 'september') - strongest signal, wins
        base = period.get("date") or period.get("start") or period.get("end")
        month_name_ = month_name[(period.get("month") or base.month)]
        period_words = {month_name_.lower(), month_name_[:3].lower(), "next month"}
        if any(re.search(rf"\b{re.escape(w)}\b", text) for w in period_words):
            return "in-period"

        # 2) Absolute date in the text decides the period match
        for piece in (title, excerpt):
            parsed = cls._parse_absolute_date(piece)
            if parsed:
                when = parsed.date()
                return "in-period" if cls._date_in_period(when, period) else "out-of-period"

        # 3) No date, no period word - generic content
        return "undated"

    @classmethod
    def _parse_relative_date(cls, text: str) -> Optional[datetime]:
        """Parse 'N minutes/hours/days/weeks/months ago' into a datetime."""
        match = re.search(
            r"(\d+)\s*(min|minute|hour|hr|day|week|month|year)s?\s+ago",
            text.lower(),
        )
        if not match:
            return None
        amount = int(match.group(1))
        unit = match.group(2)
        now = datetime.now()
        if unit.startswith("min"):
            return now - timedelta(minutes=amount)
        if unit.startswith("hour") or unit == "hr":
            return now - timedelta(hours=amount)
        if unit.startswith("day"):
            return now - timedelta(days=amount)
        if unit.startswith("week"):
            return now - timedelta(weeks=amount)
        if unit.startswith("month"):
            return now - timedelta(days=amount * 30)
        return now - timedelta(days=amount * 365)

    @classmethod
    def _parse_absolute_date(cls, text: str) -> Optional[datetime]:
        """Parse 'August 8, 2026', 'Aug 08', '2026-08-08' etc."""
        year = date.today().year

        # ISO format: 2026-08-08
        iso = re.search(r"(20\d{2})-(\d{1,2})-(\d{1,2})", text)
        if iso:
            try:
                return datetime(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
            except ValueError:
                pass

        # Month name format: 'Aug 8, 2026' or 'August 8' or 'Aug 08, 2026'
        month_match = re.search(
            r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
            r"(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?",
            text.lower(),
        )
        if month_match:
            month = cls.MONTHS.get(month_match.group(1)[:3])
            day = int(month_match.group(2))
            y = int(month_match.group(3)) if month_match.group(3) else year
            try:
                return datetime(y, month, day)
            except ValueError:
                pass

        # Day-before-month format: '17 Aug' / '17 Aug 2026' / '4 July, 2026'
        day_first = re.search(
            r"(\d{1,2})(?:st|nd|rd|th)?\s+"
            r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
            r"(?:,?\s*(20\d{2}))?",
            text.lower(),
        )
        if day_first:
            month = cls.MONTHS.get(day_first.group(2)[:3])
            day = int(day_first.group(1))
            y = int(day_first.group(3)) if day_first.group(3) else year
            try:
                return datetime(y, month, day)
            except ValueError:
                pass

        # Digit format: '08.08.2026' / '08/08/2026' / '2026/08/08'
        digit = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](20\d{2})", text)
        if digit:
            try:
                return datetime(int(digit.group(3)), int(digit.group(2)), int(digit.group(1)))
            except ValueError:
                pass

        return None

    @classmethod
    def extract_date(cls, title: str, excerpt: str) -> Optional[datetime]:
        """Extract the best-known publication date from a result's text."""
        for text in (title, excerpt):
            parsed = cls._parse_relative_date(text)
            if parsed:
                return parsed
        for text in (title, excerpt):
            parsed = cls._parse_absolute_date(text)
            if parsed:
                return parsed
        return None

    @classmethod
    def is_stale(cls, title: str, excerpt: str, freshness_days: int = None) -> bool:
        """
        True if the result's text contains a date older than freshness_days.
        Results with no detectable date are considered fresh (not stale).
        """
        if freshness_days is None:
            freshness_days = cls.DEFAULT_FRESHNESS_DAYS
        published = cls.extract_date(title, excerpt)
        if published is None:
            return False
        age_days = (datetime.now() - published).days
        return age_days > freshness_days

    @classmethod
    def _fetch_and_parse(cls, query: str, max_results: int, freshness_days: int):
        """Run one ddgs query and return (parsed_results, stale_dropped).
        Raises on network/API errors so the caller can retry."""
        from ddgs import DDGS

        # Fetch extra results so stale ones can be dropped and the count kept
        fetch_count = max(max_results * 3, 15)
        results = list(DDGS().text(query, max_results=fetch_count))

        parsed = []
        stale_dropped = 0
        for result in results:
            title = result.get("title", "")
            body = result.get("body", "")
            if cls.is_stale(title, body, freshness_days=freshness_days):
                stale_dropped += 1
                continue
            parsed.append({
                "title": title,
                "url": result.get("href", ""),
                "excerpt": body,
                "snippet": body,
                "source": "DuckDuckGo",
                "type": "organic",
            })
            if len(parsed) >= max_results:
                break
        return parsed, stale_dropped

    @classmethod
    def search(cls, query: str, max_results: int = None, timeout: int = None,
               freshness_days: int = None, anchor_date: bool = False) -> Dict[str, Any]:
        """
        Perform a web search using DuckDuckGo (via ddgs).

        Resilience:
        - Transient ddgs failures are retried once (~1.5s pause).
        - When the date-anchored query returns no results, falls back to the
          plain query (anchoring can kill results for transactional queries
          like flight prices).

        Args:
            query: Search query string
            max_results: Maximum number of results to return
            timeout: Request timeout in seconds (unused; ddgs has its own timeouts)
            freshness_days: Drop results whose text shows a date older than this
                            (defaults to DEFAULT_FRESHNESS_DAYS)
            anchor_date: Append today's date to the query to rank fresher pages

        Returns:
            dict with search results
        """
        if max_results is None:
            max_results = cls.DEFAULT_MAX_RESULTS
        if freshness_days is None:
            freshness_days = cls.DEFAULT_FRESHNESS_DAYS

        # Try the date-anchored query first, then the plain query as fallback
        anchored = cls.anchor_query_with_date(query) if anchor_date else None
        attempts = [anchored, query] if anchored else [query]
        last_error = None
        note = ""

        for index, attempt in enumerate(attempts):
            try:
                time.sleep(cls.RATE_LIMIT_DELAY)
                parsed, stale_dropped = cls._fetch_and_parse(attempt, max_results, freshness_days)
            except Exception as e:
                last_error = str(e)
                try:
                    # Transient network failure: retry the same query once
                    time.sleep(1.5)
                    parsed, stale_dropped = cls._fetch_and_parse(attempt, max_results, freshness_days)
                    last_error = None
                except Exception as e2:
                    last_error = str(e2)
                    continue

            if not parsed and index < len(attempts) - 1:
                # Empty (e.g. rate-limited) - move on to the next query
                continue
            if not parsed and index == len(attempts) - 1:
                # Last attempt empty: retry once before giving up
                try:
                    time.sleep(2.0)
                    parsed, stale_dropped = cls._fetch_and_parse(attempt, max_results, freshness_days)
                except Exception:
                    pass

            if parsed or index == len(attempts) - 1:
                if index == 1:
                    note = " (the date-anchored query returned nothing, so the plain query was used)"
                return {
                    "query": attempt,
                    "abstract": "",
                    "answer": "",
                    "results": parsed,
                    "search_time": "",
                    "source": "DuckDuckGo",
                    "related_questions": [],
                    "stale_results_dropped": stale_dropped,
                    "note": note,
                }

        return {
            "error": last_error or "Search failed",
            "query": query,
            "results": [],
            "source": "DuckDuckGo",
        }

    @classmethod
    def format_results_for_ai(cls, search_results: Dict[str, Any]) -> str:
        """
        Format search results into a string suitable for inclusion in AI context.
        
        Args:
            search_results: Results from search() method
            
        Returns:
            Formatted string with all search results
        """
        if search_results.get("error"):
            return f"Search error: {search_results['error']}"
        
        if not search_results.get("results"):
            return "No search results found."
        
        formatted_parts = []
        for i, result in enumerate(search_results["results"], 1):
            title = result.get("title", "")[:100]
            excerpt = result.get("excerpt", "")[:300]
            url = result.get("url", "")[:200]
            source = result.get("source", "unknown")
            tag = result.get("period_tag", "")

            prefix = f"{i}. {tag} {title}" if tag else f"{i}. {title}"
            part = f"{prefix}\n   Source: {source}\n   Excerpt: {excerpt}"
            if url:
                part += f"\n   URL: {url}"
            formatted_parts.append(part)
        
        return "\n\n".join(formatted_parts)

    @classmethod
    def extract_fare_pairs(cls, html: str) -> List[Dict[str, str]]:
        """Deterministic date+price extraction from a fare page's HTML.

        Pipeline: embedded JSON/script data -> visible text -> regex
        fallback. Returns a deduped list of {'date': '2026-08-19',
        'price': '10,898'} dicts (empty on garbage)."""

        # ---------- candidates: embedded JSON first, then visible text ----------
        candidates = []
        for match in re.finditer(
            r"<script[^>]*type=[\"']application/json[\"'][^>]*>(.*?)</script>",
            html,
            re.IGNORECASE | re.DOTALL,
        ):
            candidates.append(match.group(1))
        next_data = re.search(r"__NEXT_DATA__\s*=\s*(\{.*?\})\s*</script>", html, re.DOTALL)
        if next_data:
            candidates.append(next_data.group(1))
        # visible text: strip scripts/styles/tags
        visible = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.IGNORECASE | re.DOTALL)
        visible = re.sub(r"<[^>]+>", " ", visible)
        visible = re.sub(r"&nbsp;|&#\d+;|&amp;", " ", visible)
        candidates.append(visible)

        # ---------- date token patterns ----------
        month_abbr = r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
        patterns = [
            (re.compile(
                rf"({month_abbr})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?"
                r"(?:,?\s*(20\d{2}))?", re.IGNORECASE
            ), "month_first"),  # 'Aug 19' / 'Aug 19, 2026'
            (re.compile(
                rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({month_abbr})[a-z]*\.?"
                r"(?:,?\s*(20\d{2}))?", re.IGNORECASE
            ), "day_first"),  # '19 Aug 2026'
            (re.compile(
                rf"(\d{{1,2}})(?:st|nd|rd|th)?\s*"
                r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?", re.IGNORECASE
            ), "weekday_first"),  # '19 Wed' in stacked fare calendars
            (re.compile(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})"), "iso"),
        ]
        price_pattern = re.compile(r"(?:₹|rs\.?|inr|rupees?)\s*([\d,]{4,9})", re.IGNORECASE)

        pairs: Dict[tuple, Dict[str, str]] = {}
        for text in candidates:
            for date_pat, kind in patterns:
                for date_match in date_pat.finditer(text):
                    if kind == "month_first":
                        month = cls.MONTHS.get(date_match.group(1)[:3].lower())
                        day = int(date_match.group(2))
                        year = int(date_match.group(3)) if date_match.group(3) else date.today().year
                    elif kind == "day_first":
                        day = int(date_match.group(1))
                        month = cls.MONTHS.get(date_match.group(2)[:3].lower())
                        year = int(date_match.group(3)) if date_match.group(3) else date.today().year
                    elif kind == "weekday_first":
                        # No month in the text: assume current month, or the
                        # next one when the day already passed (fare
                        # calendars list the upcoming ~30 days). The caller's
                        # period filter drops anything mis-attributed.
                        today = date.today()
                        day = int(date_match.group(1))
                        if day >= today.day:
                            month, year = today.month, today.year
                        else:
                            year = today.year + (1 if today.month == 12 else 0)
                            month = (today.month % 12) + 1
                    else:
                        year, month, day = (
                            int(date_match.group(1)),
                            int(date_match.group(2)),
                            int(date_match.group(3)),
                        )
                    if not month:
                        continue
                    try:
                        when = date(year, month, day)
                    except ValueError:
                        continue

                    window = text[max(0, date_match.start() - 80): date_match.end() + 80]
                    price_matches = list(price_pattern.finditer(window))
                    if not price_matches:
                        continue
                    price_match = min(
                        price_matches,
                        key=lambda pm: abs(pm.start() - date_match.start()),
                    )
                    price = price_match.group(1).replace(",", "")
                    pairs[(when.isoformat(), price)] = {
                        "date": when.isoformat(),
                        "price": price,
                    }
        return list(pairs.values())

    @classmethod
    def resolve_redirect_url(cls, url: str) -> str:
        """Unwrap search-engine tracking redirects (bing.com/aclick,
        google.com/url) to the real destination URL.

        The destination is carried in the 'u'/'url' query parameter as
        base64 text that is itself URL-encoded (unquote -> b64decode ->
        unquote). Any failure returns the original URL unchanged."""
        if not url:
            return ""
        from urllib.parse import urlparse, parse_qs, unquote as unq
        import base64

        try:
            parsed = urlparse(url)
            if "aclick" in parsed.path:
                encoded = parse_qs(parsed.query).get("u", [""])[0]
                if not encoded:
                    return url
                b64 = unq(encoded)
                raw = base64.b64decode(b64 + "=" * (-len(b64) % 4)).decode(
                    "utf-8", "ignore"
                )
                real = unq(raw)
            elif "google.com" in parsed.netloc and "/url" in parsed.path:
                # google.com/url carries a plain URL-encoded destination in q=
                real = unq(parse_qs(parsed.query).get("q", [""])[0])
            else:
                return url
            return real if real.startswith(("http://", "https://")) else url
        except Exception:
            return url

    @classmethod
    def fetch_page_fares(cls, url: str) -> List[Dict[str, str]]:
        """Targeted enrichment: fetch a fare page and extract dated fares.

        Best-effort only: any failure (network, timeout, block, garbage)
        returns [] so the caller's existing grounding behavior is never
        weakened."""
        if not url:
            return []
        try:
            import requests

            response = requests.get(
                url,
                timeout=8,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/126.0 Safari/537.36"
                    ),
                    "Accept-Language": "en-IN,en;q=0.9",
                },
            )
            if response.status_code != 200:
                return []
            return cls.extract_fare_pairs(response.text)
        except Exception:
            return []

    @classmethod
    def integrate_with_ai(cls, user_message: str, ai_response_template: str = None) -> Dict[str, Any]:
        """
        Full integration: check if search needed, search, and format for AI.
        
        Args:
            user_message: The user's original message
            ai_response_template: Optional template for how to present search results
        
        Returns:
            dict with search info and formatted context
        """
        # Step 1: Check if search is needed
        intent = cls.needs_search(user_message)
        
        if not intent["requires"]:
            return {
                "search_needed": False,
                "reason": intent["reason"],
                "formatted_context": None,
            }
        
        # Step 2: Perform search
        query = intent.get("suggested_query") or user_message
        search_results = cls.search(query, max_results=5)
        
        # Step 3: Format for AI
        formatted_context = cls.format_results_for_ai(search_results)
        
        # Step 4: Build AI prompt addition
        ai_addition = f"""
**Current Information from Web Search:**
{formatted_context}

**Important Instructions:**
- Do not fabricate information not present in the search results above
- If the search results don't fully answer the question, acknowledge what information is available
- Cite sources when possible (include the search result numbers)
- If the information seems unreliable, say so and explain why
"""
        
        return {
            "search_needed": True,
            "reason": intent["reason"],
            "suggested_query": intent.get("suggested_query") or user_message,
            "risk_level": intent["risk_level"],
            "formatted_context": formatted_context,
            "ai_addition": ai_addition,
            "search_results": search_results,
        }