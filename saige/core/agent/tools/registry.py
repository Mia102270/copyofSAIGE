from typing import Dict, Optional, Type, List
from .base import BaseTool

# Global tool registry - stores tool classes, not instances
_TOOL_REGISTRY: Dict[str, Type[BaseTool]] = {}


def register_tool(tool_class: Type[BaseTool]) -> None:
    """
    Register a tool class in the global registry.
    
    Args:
        tool_class: Tool class to register (must be a subclass of BaseTool)
    """
    if not issubclass(tool_class, BaseTool):
        raise TypeError(f"{tool_class.__name__} must be a subclass of BaseTool")
    _TOOL_REGISTRY[tool_class.get_name()] = tool_class


def get_tool_class_by_name(name: str) -> Optional[Type[BaseTool]]:
    """Get a tool class by its name."""
    return _TOOL_REGISTRY.get(name)


def get_all_tool_classes() -> Dict[str, Type[BaseTool]]:
    """Get all registered tool classes."""
    return dict(_TOOL_REGISTRY)

def get_all_tool_names() -> List[str]:
    """Get names of all registered tools."""
    return list(_TOOL_REGISTRY.keys())

def clear_tools() -> None:
    """Clear all registered tools."""
    _TOOL_REGISTRY.clear()