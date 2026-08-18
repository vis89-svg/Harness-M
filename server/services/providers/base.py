class AIProvider:
    """Abstract base class for AI providers"""
    
    def generate(self, messages, **kwargs):
        """Generate a response given messages"""
        raise NotImplementedError
    
    def stream(self, messages, **kwargs):
        """Stream a response given messages"""
        raise NotImplementedError
    
    def supports_tools(self):
        """Whether this provider supports tool calling"""
        return False
    
    def get_context_limit(self):
        """Maximum context tokens"""
        raise NotImplementedError