from abc import ABC, abstractmethod
from typing import Dict, Any, Callable

try:
    from langchain.tools import tool
except ImportError:
    def tool(name: str, description: str = ""):
        """Fallback decorator for local smoke tests without LangChain installed."""
        def decorator(func: Callable) -> Callable:
            func.name = name
            func.description = description
            return func

        return decorator

class BaseTool(ABC):
    """Abstract base class for all tools."""

    @classmethod
    @abstractmethod
    def get_name(cls) -> str:
        """Get the name of the tool."""
        pass
    
    @classmethod
    @abstractmethod
    def get_description(cls) -> str:
        """Get the description of the tool."""
        pass
    
    @abstractmethod
    def get_implementation(self) -> Callable:
        """
        Return the actual function implementation.
        For example:
        @tool(self.__class__.get_name(), description=self.__class__.get_description())
        def implementation(self, *args, **kwargs):
            pass
        """
        pass
