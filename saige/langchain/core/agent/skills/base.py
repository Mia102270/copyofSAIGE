from abc import ABC, abstractmethod
from typing import Dict, Any, Callable

class BaseSkill(ABC):
    """Abstract base class for all skills."""

    @classmethod
    @abstractmethod
    def get_name(cls) -> str:
        """Get the name of the skill."""
        pass
    
    @classmethod
    @abstractmethod
    def get_description(cls) -> str:
        """Get the description of the skill."""
        pass
    
    @abstractmethod
    def get_implementation(self) -> Callable:
        """
        Return the actual skill implementation.
        """
        pass