import os
import json
from groq import Groq
from .base import AIProvider


class GroqProvider(AIProvider):
    def __init__(self):
        self.client = Groq(api_key=os.getenv("GROQ_API_KEY") or "")
    
    def generate(self, messages, model="openai/gpt-oss-20b", **kwargs):
        """Generate a response using Groq"""
        response = self.client.chat.completions.create(
            model=model,
            messages=messages,
            **kwargs,
        )
        
        return {
            "content": response.choices[0].message.content,
            "model": model,
            "token_count": response.usage.total_tokens,
        }
    
    def stream(self, messages, model="openai/gpt-oss-20b", **kwargs):
        """Stream a response using Groq"""
        stream = self.client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            **kwargs,
        )
        
        return stream
    
    def supports_tools(self):
        return True
    
    def get_context_limit(self):
        return 128000  # Groq context limit
    
    def generate_with_tools(self, messages, tools=None, tool_choice="auto", **kwargs):
        """
        Generate a response with tool calling capability.
        
        Args:
            messages: List of message dicts (last message should be user message)
            tools: List of tool schemas (from services.tools)
            tool_choice: "auto", "none", or specific tool name
            **kwargs: Additional arguments
        
        Returns:
            dict with AI response and optionally tool call results
        """
        if tools is None:
            from services.tools import get_tool_schemas
            tools = get_tool_schemas()
        
        response = self.client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice=tool_choice,
            **kwargs,
        )
        
        # Check if the model decided to use a tool
        if response.choices[0].finish_reason == "tool_calls":
            tool_calls = response.choices[0].message.tool_calls
            
            # Collect tool call results
            tool_results = []
            for tool_call in tool_calls:
                tool_name = tool_call.function.name
                tool_args = json.loads(tool_call.function.arguments)
                
                # Get the tool and execute it
                from services.tools import get_tool
                tool = get_tool(tool_name)
                if tool:
                    result = tool.execute(tool_args)
                    tool_results.append({
                        "tool": tool_name,
                        "arguments": tool_args,
                        "result": result,
                    })
            
            # Create follow-up messages with tool results
            followup_messages = messages + [
                response.choices[0].message,
                {"role": "tool", "content": json.dumps(tool_results)}
            ]
            
            # Get the final response from the AI
            final_response = self.client.chat.completions.create(
                model=model,
                messages=followup_messages,
                **kwargs,
            )
            
            return {
                "content": final_response.choices[0].message.content,
                "model": model,
                "token_count": final_response.usage.total_tokens if hasattr(final_response, 'usage') else 0,
                "tool_calls": tool_results,
                "tool_used": tool_calls[0].function.name if tool_calls else None,
            }
        else:
            # No tool used, return normal response
            return {
                "content": response.choices[0].message.content,
                "model": model,
                "token_count": response.usage.total_tokens,
                "tool_calls": [],
                "tool_used": None,
            }