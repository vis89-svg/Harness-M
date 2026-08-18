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
        
        # Determine risk level
        if found_keywords and risk_found:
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
        )
        
        return {
            "requires": requires_search,
            "reason": cls._get_reason(found_keywords, risk_found, risk_level),
            "suggested_query": suggested_query,
            "risk_level": risk_level,
        }
    
    @staticmethod
    def _get_reason(found_keywords, risk_found, risk_level):
        """Generate human-readable reason for search requirement."""
        reasons = []
        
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