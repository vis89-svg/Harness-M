import json
import re


class ModelClassifier:
    """
    AI-assisted task classification for model selection.
    
    Classifies user requests to determine the appropriate model,
    complexity level, and task type.
    """
    
    # Task type markers
    TASK_MARKERS = {
        "coding": [
            "function", "class", "import", "python", "javascript", "html",
            "css", "debug", "error", "script", "variable", "loop",
            "array", "object", "api", "endpoint", "framework"
        ],
        "analysis": [
            "analyze", "compare", "evaluate", "examine", "inspect",
            "investigate", "contrast", "distinguish"
        ],
        "creative": [
            "write", "story", "poem", "creative", "imagine", "compose",
            "draft", "narrative", "character", "plot"
        ],
        "conversation": [
            "how", "what", "why", "chat", "talk", "discuss",
            "question", "explain", "understand"
        ]
    }
    
    # Complexity indicators
    COMPLEXITY_HIGH_MARKERS = [
        "architecture", "design", "optimize", "comprehensive",
        "entire system", "major refactor", "redesign"
    ]
    
    COMPLEXITY_MEDIUM_MARKERS = [
        "compare", "explain", "describe", "detail",
        "example", "step by step"
    ]
    
    @classmethod
    def classify(cls, user_message):
        """
        Classify a user message and return model recommendations.
        
        Args:
            user_message: str - The user's input message
            
        Returns:
            dict with keys:
                - "task": str - Detected task type (coding/analysis/creative/conversation/other)
                - "complexity": str - "low"/"medium"/"high"
                - "recommended_model": str - Suggested model name
                - "provider": str - Suggested provider name
                - "estimated_tokens": int - Rough token estimate
                - "suggested_temperature": float - Recommended temperature setting
        """
        content = user_message.lower() if isinstance(user_message, str) else str(user_message).lower()
        content_words = set(content.split())
        
        # Determine task type
        task = "conversation"  # default
        task_scores = {}
        
        for task_type, markers in cls.TASK_MARKERS.items():
            score = len(content_words.intersection(markers))
            task_scores[task_type] = score
        
        # Find highest scoring task
        if max(task_scores.values()) > 0:
            task = max(task_scores, key=task_scores.get)
        
        # Determine complexity
        complexity = "low"
        if any(marker in content_words for marker in cls.COMPLEXITY_HIGH_MARKERS):
            complexity = "high"
        elif any(marker in content_words for marker in cls.COMPLEXITY_MEDIUM_MARKERS):
            complexity = "medium"
        elif len(content_words) > 50:
            complexity = "medium"
        
        # Select recommended model based on task and complexity
        model_recommendations = {
            ("coding", "high"): {
                "model": "openai/gpt-oss-120b",
                "provider": "groq",
                "temperature": 0.0,
                "estimated_tokens": 4096
            },
            ("coding", "medium"): {
                "model": "openai/gpt-oss-120b",
                "provider": "groq",
                "temperature": 0.2,
                "estimated_tokens": 2048
            },
            ("coding", "low"): {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.2,
                "estimated_tokens": 1024
            },
            ("analysis", "high"): {
                "model": "openai/gpt-oss-120b",
                "provider": "groq",
                "temperature": 0.3,
                "estimated_tokens": 2048
            },
            ("analysis", "medium"): {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.5,
                "estimated_tokens": 1024
            },
            ("analysis", "low"): {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.7,
                "estimated_tokens": 512
            },
            ("creative", None): {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.8,
                "estimated_tokens": 1024
            },
            ("conversation", None): {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.7,
                "estimated_tokens": 512
            },
            ("other", None): {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.7,
                "estimated_tokens": 512
            }
        }
        
        # Get recommendation for detected task/complexity
        key = (task, complexity)
        rec = (
            model_recommendations.get(key)
            or model_recommendations.get((task, None))
            or model_recommendations.get(("conversation", None))
            or {
                "model": "openai/gpt-oss-20b",
                "provider": "groq",
                "temperature": 0.7,
                "estimated_tokens": 512,
            }
        )
        
        # Estimate tokens based on message length
        token_estimate = min(len(user_message.split()) * 2, rec.get("estimated_tokens", 512))
        
        return {
            "task": task,
            "complexity": complexity,
            "recommended_model": rec["model"],
            "provider": rec["provider"],
            "estimated_tokens": token_estimate,
            "suggested_temperature": rec["temperature"],
        }
    
    @classmethod
    def should_use_tools(cls, user_message):
        """
        Determine if tool use is required for this message.
        
        Returns:
            dict with "use_tools": bool and "reason": str
        """
        content = user_message.lower() if isinstance(user_message, str) else str(user_message).lower()
        
        tool_markers = {
            "calculate": ["calculate", "compute", "solve", "math", "equation"],
            "search": ["search", "find", "look up", "current", "today", "news", "weather"],
            "file": ["file", "document", "read", "upload", "search in"],
            "api": ["api", "endpoint", "fetch", "request", "call"]
        }
        
        detected_tools = []
        for tool_type, markers in tool_markers.items():
            if any(marker in content for marker in markers):
                detected_tools.append(tool_type)
        
        return {
            "use_tools": len(detected_tools) > 0,
            "detected_tools": detected_tools,
            "reason": f"Detected tool needs: {', '.join(detected_tools)}" if detected_tools else "No tools required"
        }
    
    @classmethod
    def format_classification(cls, classification):
        """Format classification result for display/logging"""
        return (
            f"Task: {classification['task']} | "
            f"Complexity: {classification['complexity']} | "
            f"Model: {classification['recommended_model']} | "
            f"Temp: {classification['suggested_temperature']} | "
            f"Tokens: {classification['estimated_tokens']}"
        )