"""Base class and registry for all tools.

Tools are deterministic server-side helpers. The model never calls them
directly; the ToolRouter (services.tools.router) decides which tool
applies and injects the result as grounded evidence into the context.
"""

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
        if cls.name and cls is not Tool:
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


# Import tool implementations so their __init_subclass__ registers them.
from services.tools.calculator import CalculatorTool  # noqa: E402,F401
from services.tools.datetime_tool import DateTimeTool  # noqa: E402,F401


TOOL_REGISTRY = Tool._registry


def get_available_tools() -> List[Tool]:
    """Get all registered tools."""
    return Tool.get_all_tools()


def get_tool_schemas() -> List[Dict[str, Any]]:
    """Get JSON schemas for all available tools."""
    return [tool.to_dict() for tool in get_available_tools()]