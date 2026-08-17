from typing import Dict, Optional, Type, List
from .base import BaseSkill

# Global skill registry - stores skill classes, not instances
_SKILL_REGISTRY: Dict[str, Type[BaseSkill]] = {}


def register_skill(skill_class: Type[BaseSkill]) -> None:
    """
    Register a skill class in the global registry.
    
    Args:
        skill_class: Skill class to register (must be a subclass of BaseSkill)
    """
    if not issubclass(skill_class, BaseSkill):
        raise TypeError(f"{skill_class.__name__} must be a subclass of BaseSkill")
    _SKILL_REGISTRY[skill_class.get_name()] = skill_class


def get_skill_class_by_name(name: str) -> Optional[Type[BaseSkill]]:
    """Get a skill class by its name."""
    return _SKILL_REGISTRY.get(name)


def get_all_skill_classes() -> Dict[str, Type[BaseSkill]]:
    """Get all registered skill classes."""
    return dict(_SKILL_REGISTRY)

def get_all_skill_names() -> List[str]:
    """Get names of all registered skills."""
    return list(_SKILL_REGISTRY.keys())

def clear_skills() -> None:
    """Clear all registered skills."""
    _SKILL_REGISTRY.clear()