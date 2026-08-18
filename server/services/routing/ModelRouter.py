import re
from services.providers.groq import GroqProvider


def is_simple_question(user_message, context=None):
    """Detect if the user message is a simple question"""
    content = user_message.lower() if isinstance(user_message, str) else str(user_message).lower()
    
    simple_markers = [
        "what is", "how to", "define", "who is", "where is",
        "explain", "tell me about", "meaning of"
    ]
    
    return any(marker in content for marker in simple_markers)


def is_coding_task(user_message, context=None):
    """Detect if the user message is a coding task"""
    content = user_message.lower() if isinstance(user_message, str) else str(user_message).lower()
    
    coding_markers = [
        "function", "class", "import", "from", "python", "javascript",
        "html", "css", "debug", "error", "script"
    ]
    
    # Count coding markers
    marker_count = sum(1 for marker in coding_markers if marker in content)
    return marker_count >= 2  # At least 2 markers


def is_complex_reasoning(user_message, context=None):
    """Detect if the user message requires complex reasoning"""
    content = user_message.lower() if isinstance(user_message, str) else str(user_message).lower()
    
    reasoning_markers = [
        "analyze", "compare", "evaluate", "optimize", "complex",
        "architecture", "design", "framework", "methodology"
    ]
    
    return any(marker in content for marker in reasoning_markers)


class ModelRouter:
    """Deterministic model router for request dispatching"""
    
    # Routing rules: (condition_func, provider_name, model_name)
    ROUTING_RULES = [
        # Simple questions -> fast, capable model
        (is_simple_question, "groq", "openai/gpt-oss-20b"),
        
        # Coding tasks -> strong reasoning model
        (is_coding_task, "groq", "openai/gpt-oss-120b"),
        
        # Complex reasoning -> strongest model
        (is_complex_reasoning, "groq", "openai/gpt-oss-120b"),
    ]
    
    @classmethod
    def route(cls, user_message, context=None, available_models=None):
        """
        Route a user message to the appropriate model.
        
        Input:
            user_message: str - The user's message
            context: dict - Optional conversation context
            available_models: list - Optional list of available models
        
        Output:
            {"provider": "groq", "model": "openai/gpt-oss-20b"}
        """
        for condition, provider_name, model_name in cls.ROUTING_RULES:
            if condition(user_message, context):
                return {
                    "provider": provider_name,
                    "model": model_name,
                    "reason": f"Matched rule: {condition.__name__}"
                }
        
        # Default: simple question model
        return {
            "provider": "groq",
            "model": "openai/gpt-oss-20b",
            "reason": "Default routing - simple question model"
        }
    
    @classmethod
    def route_with_complexity(cls, user_message, context=None):
        """
        Route and assess complexity.
        
        Output:
            {
                "provider": "groq",
                "model": "openai/gpt-oss-20b",
                "complexity": "low"|"medium"|"high",
                "reason": str
            }
        """
        content = user_message.lower() if isinstance(user_message, str) else str(user_message).lower()
        
        # Assess complexity based on content characteristics
        complexity = "low"
        if len(content) > 200:
            complexity = "high"
        elif len(content) > 80:
            complexity = "medium"
        
        # Check for complex indicators
        complex_indicators = ["analyze", "optimize", "design", "architecture", "comprehensive"]
        if any(indicator in content for indicator in complex_indicators):
            complexity = "high"
        elif any(indicator in content for indicator in ["compare", "explain", "describe"]):
            complexity = "medium"
        
        routing = cls.route(user_message, context)
        
        return {
            "provider": routing["provider"],
            "model": routing["model"],
            "complexity": complexity,
            "reason": routing["reason"]
        }