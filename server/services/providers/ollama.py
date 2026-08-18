import os
import requests
from .base import AIProvider


class OllamaProvider(AIProvider):
    """Provider for local Ollama runtime"""
    
    def __init__(self):
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        self.model = os.getenv("OLLAMA_MODEL", "llama3")
    
    def _client(self):
        """Get the Ollama API client"""
        return self.base_url
    
    def generate(self, messages, model=None, **kwargs):
        """Generate a response using Ollama"""
        model_name = model or self.model
        url = f"{self.base_url}/api/chat"
        
        payload = {
            "model": model_name,
            "messages": messages,
            "stream": False,
            **kwargs,
        }
        
        try:
            response = requests.post(url, json=payload)
            if response.status_code == 200:
                data = response.json()
                return {
                    "content": data.get("message", {}).get("content", ""),
                    "model": model_name,
                    "token_count": data.get("prompt_eval_count", 0) + data.get("eval_count", 0),
                }
            else:
                raise Exception(f"Ollama error: {response.text}")
        except Exception as e:
            raise Exception(f"Could not connect to Ollama at {self.base_url}: {e}")
    
    def stream(self, messages, model=None, **kwargs):
        """Stream a response using Ollama"""
        model_name = model or self.model
        url = f"{self.base_url}/api/chat/stream"
        
        payload = {
            "model": model_name,
            "messages": messages,
            "stream": True,
            **kwargs,
        }
        
        try:
            response = requests.post(url, json=payload, stream=True)
            if response.status_code == 200:
                return response.iter_content(chunk_size=8192)
            else:
                raise Exception(f"Ollama stream error: {response.text}")
        except Exception as e:
            raise Exception(f"Could not connect to Ollama stream at {self.base_url}: {e}")
    
    def supports_tools(self):
        # Tool support depends on Ollama model version
        return False
    
    def get_context_limit(self):
        # Llama models typically have large context limits
        return 128000