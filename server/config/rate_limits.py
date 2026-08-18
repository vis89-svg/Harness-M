"""
Rate limits configuration for <50 user target.

Core principle (Phase 18): Do not ask the AI to enforce security or rate limits.
Django enforces these limits using database/backend storage.
"""

# Default rate limits for <50 user target
RATE_LIMITS = {
    # Per-user limits
    "requests_per_minute": 60,
    "requests_per_hour": 500,
    "requests_per_day": 1000,
    
    # Message size limits
    "max_message_size": 10000,  # characters
    "max_context_size": 100000,  # tokens
    "max_tokens_per_request": 4096,
    
    # Model-specific token limits
    "model_token_limits": {
        "openai/gpt-oss-20b": 8192,
        "openai/gpt-oss-120b": 16384,
        "groq/compound-mini": 8192,
    },
    
    # Cost estimates (per 1k tokens)
    "cost_estimates": {
        "openai/gpt-oss-20b": 0.00015,  # USD per 1k tokens
        "openai/gpt-oss-120b": 0.0006,
        "groq/compound-mini": 0.00025,
    }
}


class RateLimitExceeded(Exception):
    """Exception raised when rate limit is exceeded"""
    pass


class RateLimitChecker:
    """
    Rate limit checker for Django.
    
    In production, this would use Redis or database storage.
    For V1, uses simple in-memory tracking with per-user isolation.
    """
    
    def __init__(self, request):
        self.request = request
        self.user = getattr(request, 'user', None)
        self.ip_address = self._get_ip_address()
        self.now = self._get_current_time()
    
    def _get_ip_address(self):
        """Get client IP address for rate limiting"""
        x_forwarded_for = self.request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0].strip()
        else:
            ip = self.request.META.get('REMOTE_ADDR', '0.0.0.0')
        return ip
    
    def _get_current_time(self):
        """Get current datetime"""
        from datetime import datetime
        return datetime.now()
    
    def _check_minute_limit(self):
        """Check per-minute rate limit"""
        from django.core.cache import cache
        from django.conf import settings
        
        # Use Django cache for distributed rate limiting
        cache_key = f"rate_limit:minute:{self.user.id if self.user else self.ip_address}:{self.now.minute}"
        current_count = cache.get(cache_key, 0)
        
        minute_limit = RATE_LIMITS["requests_per_minute"]
        
        if current_count >= minute_limit:
            return False, f"Rate limit exceeded: {minute_limit} requests/minute"
        
        # Increment counter
        cache.set(cache_key, current_count + 1, 60)  # Expire in 60 seconds
        return True, None
    
    def _check_daily_limit(self):
        """Check per-day rate limit"""
        from django.core.cache import cache
        from django.conf import settings
        from datetime import date
        
        today = date.today()
        cache_key = f"rate_limit:day:{self.user.id if self.user else self.ip_address}:{today}"
        current_count = cache.get(cache_key, 0)
        
        daily_limit = RATE_LIMITS["requests_per_day"]
        
        if current_count >= daily_limit:
            return False, f"Rate limit exceeded: {daily_limit} requests/day"
        
        # Increment counter
        cache.set(cache_key, current_count + 1, 86400)  # Expire in 24 hours
        return True, None
    
    def check(self):
        """
        Check all rate limits for the current request.
        
        Returns:
            (bool, str|None): (allowed, error_message)
        """
        # Check minute limit
        minute_ok, minute_error = self._check_minute_limit()
        if not minute_ok:
            return False, minute_error
        
        # Check daily limit
        daily_ok, daily_error = self._check_daily_limit()
        if not daily_ok:
            return False, daily_error
        
        return True, None


def rate_limit_view(view_func):
    """
    Decorator for API views to enforce rate limits.
    
    Usage:
        @action(detail=True, methods=["post"])
        @rate_limit_view
        def send(self, request, pk=None):
            ...
    """
    def wrapper(request, *args, **kwargs):
        from rest_framework.response import Response
        from rest_framework import status
        
        checker = RateLimitChecker(request)
        allowed, error_message = checker.check()
        
        if not allowed:
            return Response(
                {"error": error_message},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        
        return view_func(request, *args, **kwargs)
    
    return wrapper