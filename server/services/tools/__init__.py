"""Base class and registry for all available tools."""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List


class Tool(ABC):
    """Base class for all tools that can be called by the AI."""
    
    name: str = None  # Subclasses must set this
    description: str = ""
    _registry: Dict[str, "Tool"] = {}
    
    def __init_subclass__(cls, **kwargs):
        """Automatic registry on subclass creation."""
        super().__init_subclass__(**kwargs)
        if cls.name:
            Tool._registry[cls.name] = cls()
    
    @abstractmethod
    def execute(self, arguments: Dict[str, Any]) -> Any:
        """Execute the tool with the given arguments."""
        pass
    
    @abstractmethod
    def get_schema(self) -> Dict[str, Any]:
        """Return JSON schema for tool parameters."""
        pass
    
    def to_dict(self) -> Dict[str, Any]:
        """Return dict representation for AI consumption."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.get_schema(),
            },
        }
    
    @classmethod
    def get_tool(cls, name: str) -> Optional["Tool"]:
        """Get a registered tool by name."""
        return cls._registry.get(name)
    
    @classmethod
    def get_all_tools(cls) -> List["Tool"]:
        """Get all registered tools."""
        return list(cls._registry.values())


class CalculatorTool(Tool):
    """Tool for calculating mathematical expressions."""
    
    name = "calculator"
    description = "Calculate mathematical expressions and evaluations"
    
    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Mathematical expression to evaluate",
                }
            },
            "required": ["expression"],
        }
    
    def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the calculator tool."""
        import re
        
        expression = arguments.get("expression", "")
        
        # Simple safe evaluation - only numbers and basic operators
        if not expression or not re.match(r'^[\d+\-*/().\s]+$', expression):
            return {"error": "Invalid expression: only numbers and +, -, *, /, (, ) allowed"}
        
        try:
            # Use eval with restricted globals
            result = eval(expression, {"__builtins__": {}}, {})
            return {"result": result, "expression": expression}
        except Exception as e:
            return {"error": str(e), "expression": expression}


class WebSearchTool(Tool):
    """Tool for searching the web for current information."""
    
    name = "web_search"
    description = "Search the web for current information and facts"
    
    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query string",
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return (default: 5)",
                    "default": 5,
                }
            },
            "required": ["query"],
        }
    
    def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the web search tool."""
        import requests
        import json
        
        query = arguments.get("query", "")
        num_results = arguments.get("num_results", 5)
        
        # Use DuckDuckGo instant answer API (no API key required)
        try:
            url = f"https://api.duckduckgo.com/"
            params = {
                "q": query,
                "format": "json",
                "no_redirect": 1,
                "no_html": 1,
            }
            response = requests.get(url, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                results = []
                
                # Add abstract if available
                if data.get("Abstract"):
                    results.append({
                        "title": data.get("Topic", "Search Result"),
                        "url": data.get("AbstractURL", ""),
                        "excerpt": data.get("Abstract", ""),
                        "source": "DuckDuckGo"
                    })
                
                # Add related topics
                if data.get("RelatedTopics"):
                    for topic in data["RelatedTopics"][:num_results - len(results)]:
                        if isinstance(topic, dict) and topic.get("Text"):
                            text = topic["Text"]
                            # Extract URL if present
                            url_start = text.find("://")
                            url = text[url_start:] if url_start > 0 else ""
                            clean_text = text.replace(url, "").strip("|") if url else text
                            results.append({
                                "title": topic.get("Title", "Search Result"),
                                "url": url,
                                "excerpt": clean_text[:300],
                                "source": "DuckDuckGo"
                            })
                
                return {
                    "query": query,
                    "results": results[:num_results],
                    "source": "DuckDuckGo",
                    "total_available": len(data.get("RelatedTopics", [])) + (1 if data.get("Abstract") else 0)
                }
            else:
                return {
                    "error": f"Search API returned status {response.status_code}",
                    "query": query
                }
                
        except Exception as e:
            return {
                "error": str(e),
                "query": query,
                "source": "DuckDuckGo"
            }


class FileSearchTool(Tool):
    """Tool for searching within uploaded files/documents."""
    
    name = "file_search"
    description = "Search within uploaded documents and knowledge bases"
    
    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query to find in files",
                },
                "file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Specific file IDs to search in (optional)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of results (default: 5)",
                    "default": 5,
                }
            },
            "required": ["query"],
        }
    
    def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the file search tool."""
        # This would integrate with the file upload/RAG system
        # For V1, return structured placeholder
        return {
            "query": arguments.get("query", ""),
            "results": [],
            "note": "File search available after file uploads are implemented (Phase 19+)",
            "source": "FileSearchTool (stub)"
        }


class DatabaseTool(Tool):
    """Tool for querying the Django/Supabase database."""
    
    name = "database"
    description = "Query the application database for records"
    
    def get_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "SQL-like query or description of data needed",
                },
                "table": {
                    "type": "string",
                    "description": "Optional table name filter",
                }
            },
            "required": ["query"],
        }
    
    def execute(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the database tool."""
        # This would integrate with the actual database
        # For V1, return structured placeholder
        return {
            "query": arguments.get("query", ""),
            "results": [],
            "note": "Database query available after full app implementation",
            "source": "DatabaseTool (stub)"
        }


# Tool registry for easy access
TOOL_REGISTRY = Tool._registry

# Pre-registered tools for V1
AVAILABLE_V1_TOOLS = [
    CalculatorTool(),
    # WebSearchTool(),  # Uncomment when web search is needed
    # FileSearchTool(),  # Uncomment after file uploads
    # DatabaseTool(),    # Uncomment after full db implementation
]


def get_tool(tool_name: str) -> Optional[Tool]:
    """Get a tool by name from the registry."""
    return Tool.get_tool(tool_name)


def get_available_tools() -> List[Tool]:
    """Get all available tools (V1 defaults)."""
    return AVAILABLE_V1_TOOLS.copy()


def get_tool_schemas() -> List[Dict[str, Any]]:
    """Get JSON schemas for all available tools."""
    return [tool.to_dict() for tool in get_available_tools()]