class ConversationSummarizer:
    """Summarizes long conversations using AI, preserving key information."""
    
    def __init__(self, ai_service):
        self.ai_service = ai_service
    
    def summarize(self, messages, model=None):
        """
        Create a structured summary of a conversation.
        
        Args:
            messages: List of Message objects from the conversation
            model: AI model to use (defaults to Groq's default)
        
        Returns:
            Dict with structured summary:
            {
                "topic": "...",
                "goals": [],
                "decisions": [],
                "requirements": [],
                "constraints": [],
                "unresolved_questions": [],
                "important_context": []
            }
        """
        if not messages:
            return self._empty_summary()
        
        # Build the conversation text for the AI
        conversation_text = self._format_messages_for_summary(messages)
        
        # Create the summarization prompt
        prompt = self._create_summary_prompt(conversation_text)
        
        # Get AI response
        summary_messages = [
            {"role": "system", "content": self._get_summary_system_prompt()},
            {"role": "user", "content": prompt}
        ]
        
        try:
            response = self.ai_service.generate(
                summary_messages, 
                model=model or "openai/gpt-oss-20b"
            )
            return self._parse_summary_response(response["content"])
        except Exception:
            return self._empty_summary()
    
    def _format_messages_for_summary(self, messages):
        """Format messages for summary generation."""
        lines = []
        for msg in messages:
            role_label = msg.role.capitalize()
            content = msg.content.strip()
            lines.append(f"{role_label}: {content}")
        return "\n".join(lines)
    
    def _create_summary_prompt(self, conversation_text):
        """Create the prompt for AI summarization."""
        return f"""Please analyze the following conversation and create a structured summary. 
        
        Extract and organize the information into these categories:
        - "topic": The main topic or theme of the conversation
        - "goals": What the user is trying to achieve
        - "decisions": Any decisions made during the conversation
        - "requirements": Requirements or constraints mentioned
        - "unresolved_questions": Any open questions or issues
        - "important_context": Any other important context or facts
        
        Format the output as JSON with these exact keys.
        
        Conversation:
        {conversation_text}"""
    
    def _get_summary_system_prompt(self):
        """Get the system prompt for summarization."""
        return ("You are an AI tasked with summarizing conversations. "
                "Extract key information and organize it into the specified categories. "
                "Output ONLY valid JSON, no other text.")
    
    def _parse_summary_response(self, response_text):
        """Parse the AI's JSON response into a structured summary."""
        import json
        try:
            # Try to extract JSON from the response
            start = response_text.find('{')
            end = response_text.rfind('}') + 1
            if start >= 0 and end > start:
                json_str = response_text[start:end]
                return json.loads(json_str)
        except (json.JSONDecodeError, ValueError):
            pass
        return self._empty_summary()
    
    def _empty_summary(self):
        """Return an empty summary structure."""
        return {
            "topic": "",
            "goals": [],
            "decisions": [],
            "requirements": [],
            "unresolved_questions": [],
            "important_context": []
        }