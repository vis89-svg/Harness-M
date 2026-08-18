"""Provider fallback handler for AI API reliability."""

from services.providers.groq import GroqProvider
from services.providers.openrouter import OpenRouterProvider


class ProviderFallback:
    """
    Manages fallback between AI providers on failure.
    
    Usage pattern:
        fallback = ProviderFallback()
        result = fallback.try_providers([groq_provider, openrouter_provider], 
                                        messages, model="openai/gpt-oss-20b")
    """
    
    def __init__(self):
        self.primary = GroqProvider()
        self.secondary = OpenRouterProvider()
        self.tertiary = None  # Can be set dynamically
    
    def set_tertiary(self, provider):
        """Set a third fallback provider"""
        self.tertiary = provider
    
    def execute_with_fallback(self, messages, model=None, 
                            fallback_providers=None, **kwargs):
        """
        Execute AI call with automatic fallback on failure.
        
        Args:
            messages: List of message dicts
            model: Model name to use
            fallback_providers: List of providers to try (defaults to [primary, secondary])
            **kwargs: Additional arguments for AI call
        
        Returns:
            dict with AI response
        """
        if fallback_providers is None:
            fallback_providers = [self.primary, self.secondary]
        
        last_error = None
        
        for i, provider in enumerate(fallback_providers):
            try:
                # Set model if specified
                if model and hasattr(provider, 'generate'):
                    # Store model info for potential use
                    pass
                
                result = provider.generate(messages, model=model, **kwargs)
                return result, i == 0  # Return result and whether it was from primary
                
            except Exception as e:
                last_error = e
                # Last provider - don't continue
                if i >= len(fallback_providers) - 1:
                    break
                # Otherwise continue to next provider
        
        # All providers failed
        return {
            "content": "",
            "model": model or "unknown",
            "token_count": 0,
            "fallback_exhausted": True,
            "error": str(last_error)
        }
    
    def execute_with_primary_fallback(self, messages, model=None, **kwargs):
        """
        Try primary provider first, fall back to secondary on failure.
        
        More intelligent: tries primary, and only falls back if it's a 
        transient error vs. an auth/validation error.
        """
        # Try primary first
        try:
            result = self.primary.generate(messages, model=model, **kwargs)
            return result, True  # Was primary
        except Exception as primary_error:
            # Check if it's a transient error worth falling back on
            error_str = str(primary_error).lower()
            transient_errors = ["timeout", "rate limit", "overloaded", "timeout",
                              "connection", "temporary", "service unavailable"]
            
            is_transient = any(term in error_str for term in transient_errors)
            
            if is_transient:
                # Fall back to secondary
                try:
                    result = self.secondary.generate(messages, model=model, **kwargs)
                    return result, False  # Was secondary
                except Exception as secondary_error:
                    # Both failed
                    return {
                        "content": "",
                        "model": model or "unknown",
                        "token_count": 0,
                        "primary_error": str(primary_error),
                        "secondary_error": str(secondary_error),
                        "fallback_exhausted": True
                    }
            else:
                # Primary error is not transient, don't fall back
                raise primary_error