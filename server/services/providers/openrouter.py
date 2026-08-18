import os
from .base import AIProvider


class OpenRouterProvider(AIProvider):
    """Provider for OpenRouter API - aggregating multiple AI models"""
    
    def __init__(self):
        self.api_key = os.getenv("OPENROUTER_API_KEY")
        if self.api_key:
            import openai
            self.client = openai.AzureOpenAI(
                api_key=self.api_key,
                base_url="https://openrouter.ai/api/v1",
            )
        else:
            self.client = None
    
    def generate(self, messages, model="anthropic/claude-3.5-sonnet", **kwargs):
        """Generate a response using OpenRouter"""
        if not self.client:
            raise ValueError("OpenRouter API key not configured")
        
        response = self.client.chat.completions.create(
            model=model,
            messages=messages,
            **kwargs,
        )
        
        return {
            "content": response.choices[0].message.content,
            "model": model,
            "token_count": response.usage.total_tokens if hasattr(response, 'usage') else 0,
        }
    
    def stream(self, messages, model="anthropic/claude-3.5-sonnet", **kwargs):
        """Stream a response using OpenRouter"""
        if not self.client:
            raise ValueError("OpenRouter API key not configured")
        
        stream = self.client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            **kwargs,
        )
        
        return stream
    
    def supports_tools(self):
        # OpenRouter tool support depends on the specific model
        return False
    
    def get_context_limit(self):
        # Varies by model, typical ~100k for newer models
        return 100000