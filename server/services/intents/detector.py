"""Intent detection for determining when web search is required."""

from typing import Dict, Any, Optional
import re


class SearchIntent:
    """Determines if a user message requires web search."""
    
    # Keywords that indicate time-sensitive or current information needs
    TIME_SENSITIVE_KEYWORDS = {
        "date", "time", "today", "tomorrow", "yesterday",
        "current", "now", "recent", "latest", "latest news",
        "breaking", "update", "announcement",
        "weather", "forecast", "temperature", "storm",
        "stock", "market", "price", "crypto", "exchange",
        "election", "vote", "poll", "results",
        "sports", "game", "score", "match", "tournament",
        "holiday", "event", "concert", "opening", "closure",
        # Travel / shopping queries need current prices
        "flight", "flights", "fare", "fares", "airfare", "ticket",
        "tickets", "airline", "hotel", "booking", "book a", "book my",
        "cheap", "cheapest", "discount", "deal", "deals", "offer",
        "offers", "cost", "costs", "price", "prices",
        "next month", "next week", "this month", "this week",
    }
    
    # Topics where AI fabrication is particularly risky
    FABRICATION_RISK_TOPICS = {
        "weather", "stock prices", "news", "current events",
        "traffic", "livestream", "session times"
    }
    
    # Patterns that suggest search is needed
    SEARCH_PATTERNS = [
        r"\b(current|latest|recent|today|this\s+week|this\s+month|next\s+month|next\s+week)\b",
        r"\b(weather|forecast|temperature)\b",
        r"\b(stock|price|market)\b",
        r"\b(news|update|announcement)\b",
        r"\b(flight|flights|fare|fares|ticket|tickets|airline|hotel)\b",
    ]

    # Entity-verification questions: a plausible-sounding answer is easy to
    # fabricate, so these always trigger search. Broad regexes catch variants
    # like "Does quantum_pickle actually exist?" and "Who created it?"
    VERIFICATION_PATTERNS = [
        r"\bcapital of\b",
        r"\b(president|prime minister|ceo|founder|owner|author) of\b",
        r"\bwho (created|developed|maintains?|wrote|designed|made|built|"
        r"discovered|invented|founded)\b",
        r"\b(created|developed|maintained|founded|written) by\b",
        r"\b(population|currency) of\b",
        r"\b(largest|biggest) (city|country|state|island)\b",
        r"\bhow does the [\w.-]+ (library|package|module|api|framework|tool) "
        r"(work|function)\b",
        r"\bis [\w.-]+ real\b",
        r"\bdoes [\w.-]+ (exist|actually exist)\b",
        r"\bis there a [\w.-]+ (library|package|country|city|company)\b",
    ]
    
    @classmethod
    def requires_search(cls, user_message: str) -> Dict[str, Any]:
        """
        Determine if a user message requires web search.
        
        Args:
            user_message: The user's input message
            
        Returns:
            dict with keys:
                - "requires": bool - Whether search is needed
                - "reason": str - Explanation why/why not
                - "suggested_query": str - Suggested search query
                - "risk_level": str - "low"|"medium"|"high"
        """
        if not user_message:
            return {
                "requires": False,
                "reason": "No user message provided",
                "suggested_query": None,
                "risk_level": "low"
            }
        
        content = user_message.lower()
        # Vowel-stripped copy catches typos like 'weathr' -> 'wthr'
        stripped = re.sub(r"[aeiou]", "", content)
        found_keywords = []

        # Check for time-sensitive keywords
        for keyword in cls.TIME_SENSITIVE_KEYWORDS:
            if keyword in content:
                found_keywords.append(keyword)
            elif (
                len(keyword) >= 4
                and re.sub(r"[aeiou]", "", keyword) in stripped
            ):
                found_keywords.append(keyword)
        
        # Check for fabrication risk topics
        risk_found = [t for t in cls.FABRICATION_RISK_TOPICS if t in content]

        # Entity-verification questions (fake-entity hallucination guard)
        verification_needed = any(
            re.search(pattern, content) for pattern in cls.VERIFICATION_PATTERNS
        )
        
        # Determine risk level
        if verification_needed:
            risk_level = "high"
        elif found_keywords and risk_found:
            risk_level = "high"
        elif found_keywords or risk_found:
            risk_level = "medium"
        else:
            risk_level = "low"
        
        # Build suggested query
        suggested_query = user_message
        if found_keywords:
            # Remove common words and time markers to create cleaner query
            import_words = {"the", "a", "an", "is", "are", "was", "were", 
                          "do", "does", "did", "but", "or", "and", "for", "to"}
            words = [w for w in content.split() if w not in import_words]
            # Remove time markers
            time_markers = {"today", "yesterday", "tomorrow", "now", "recent"}
            words = [w for w in words if w not in time_markers]
            suggested_query = " ".join(words) if words else None
        
        # Determine if search is required
        requires_search = (
            len(found_keywords) >= 1 
            or risk_level in ("medium", "high")
            or any(re.search(pattern, content) for pattern in cls.SEARCH_PATTERNS)
            or verification_needed
        )
        
        return {
            "requires": requires_search,
            "reason": cls._get_reason(
                found_keywords, risk_found, risk_level, verification_needed
            ),
            "suggested_query": suggested_query,
            "risk_level": risk_level,
            "verification_needed": verification_needed,
        }
    
    @classmethod
    def extract_entity_name(cls, user_message: str) -> Optional[str]:
        """Extract the entity name from an entity-verification question.

        'What is the capital of Westlandia?' -> 'Westlandia'
        'How does the quantum_pickle library work?' -> 'quantum_pickle'
        'Does zodialib exist?' -> 'zodialib'
        Returns None when no entity can be identified."""
        patterns = [
            r"capital of\s+([a-z0-9 ._'-]+?)(?:\?|$)",
            r"(?:population|currency) of\s+([a-z0-9 ._'-]+?)(?:\?|$)",
            r"who (?:created|developed|maintains?|wrote|designed|made|built|"
            r"discovered|invented|founded)\s+([a-z0-9 ._'-]+?)(?:\?|$)",
            r"how does the\s+([a-z0-9 ._'-]+?)\s+(?:library|package|module|"
            r"api|framework|tool)",
            r"is\s+([a-z0-9 ._'-]+?)\s+real",
            r"does\s+([a-z0-9 ._'-]+?)\s+(?:actually\s+)?exist",
            r"is there a\s+([a-z0-9 ._'-]+?)\s+(?:library|package|country|"
            r"city|company)",
        ]
        ARTIFACT_NOUNS = {
            "library", "package", "module", "tool", "app", "application",
            "framework", "system", "service", "company", "group", "band",
            "country", "city", "state", "island",
        }
        for index, pattern in enumerate(patterns):
            match = re.search(pattern, user_message, re.IGNORECASE)
            if match:
                entity = match.group(1).strip().rstrip("?.,")
                if index in (3, 6):
                    # 'the python quantum_pickle library' -> the package name
                    # is the last token before the noun
                    entity = entity.split()[-1]
                else:
                    words = entity.split()
                    if words and words[0].lower() in ("the", "a", "an"):
                        words = words[1:]
                    if words and words[-1].lower() in ARTIFACT_NOUNS:
                        words = words[:-1]
                    entity = " ".join(words)
                if entity:
                    return entity
        return None

    @classmethod
    def entity_mentioned(cls, entity: str, results) -> bool:
        """True if the entity's exact name appears in any result's text.

        Comparison is normalized (case, spaces, underscores, hyphens,
        periods removed) so 'quantum_pickle' matches 'quantum pickle' but
        'Westlandia' does NOT match results about 'Westland'."""
        target = re.sub(r"[\s_.-]+", "", entity.lower())
        if not target:
            return False
        for result in results:
            text = " ".join([
                str(result.get("title", "")),
                str(result.get("excerpt", "")),
                str(result.get("snippet", "")),
            ])
            hay = re.sub(r"[\s_.-]+", "", text.lower())
            if target in hay:
                return True
        return False

    # User-generated fiction sites: their content can never verify that a
    # real-world entity exists (e.g. a NationStates wiki 'country' named
    # Westlandia must not confirm Westlandia as real).
    FICTION_DOMAINS = (
        "nationstates.net",
        "fandom.com",
        "wikia.org",
        "worldbuilding.stackexchange.com",
        "scp-wiki.net",
    )

    @classmethod
    def is_fiction_source(cls, url: str) -> bool:
        """True when a result URL belongs to a known user-generated
        fiction/wiki sandbox that cannot verify real-world entities."""
        host = url.lower()
        return any(domain in host for domain in cls.FICTION_DOMAINS)

    @staticmethod
    def _get_reason(found_keywords, risk_found, risk_level, verification_needed=False):
        """Generate human-readable reason for search requirement."""
        reasons = []
        
        if verification_needed:
            reasons.append("entity-verification question - must not fabricate")
        
        if found_keywords:
            reasons.append(f"time-sensitive keywords: {', '.join(found_keywords)}")
        
        if risk_found:
            reasons.append(f"fabrication-risk topics: {', '.join(risk_found)}")
        
        if risk_level == "high":
            reasons.append("high risk of AI fabricating current information")
        elif risk_level == "medium":
            reasons.append("moderate risk - verify with current sources")
        
        return "; ".join(reasons) if reasons else "No specific reason detected"


# Convenience function
def check_search_intent(user_message: str) -> Dict[str, Any]:
    """Quick check if a message requires search."""
    return SearchIntent.requires_search(user_message)