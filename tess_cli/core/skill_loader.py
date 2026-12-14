
import os
import sys
import importlib
import importlib.util
import inspect
import logging
from ..skills.base_skill import BaseSkill, VALID_RISK_LEVELS
from .memory_store import resolve_tess_home

logger = logging.getLogger("SkillLoader")

class SkillLoader:
    """
    Dynamically loads skills from the 'skills' directory.
    No more hardcoding imports in cli.py! 
    """

    def __init__(self, brain, user_plugins_dir=None, mcp_registry_path=None, load_mcp=False):
        self.brain = brain
        self.registry = {}  # Map: intent -> skill_instance
        self.skills = {}    # Map: skill_name -> skill_instance
        self.mcp_registry_path = mcp_registry_path
        self.load_mcp = bool(load_mcp or mcp_registry_path is not None)
        
        # Internal Skills
        self.internal_skills_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills")
        
        # User Plugin Directory ($TESS_HOME/plugins)
        self.user_plugins_dir = user_plugins_dir or os.path.join(resolve_tess_home(), "plugins")
        if not os.path.exists(self.user_plugins_dir):
            os.makedirs(self.user_plugins_dir, exist_ok=True)

    def load_skills(self):
        """Scans the skills folder and loads all valid plugins."""
        count = 0
        
        # 1. Load Internal Skills
        count += self._load_from_directory(self.internal_skills_dir, is_internal=True)
        
        # 2. Load User Plugins (Overrides internal if conflict)
        count += self._load_from_directory(self.user_plugins_dir, is_internal=False)

        # 3. Load Configured MCP Server Tools (if enabled)
        if self.load_mcp:
            from .mcp_client import load_mcp_skills
            for mcp_skill in load_mcp_skills(registry_path=self.mcp_registry_path):
                mcp_skill.brain = self.brain
                self._register_skill(mcp_skill)
                count += 1

        logger.info(f"🎉 Total skills loaded: {count}")
        return self.registry

    def _load_from_directory(self, directory, is_internal=True):
        """Helper to scan a directory for skill plugins."""
        if not os.path.exists(directory): return 0
        
        logger.info(f"🔎 Scanning for skills in: {directory}")
        loaded_count = 0
        
        # Add to sys.path if user directory so imports work
        if not is_internal and directory not in sys.path:
            sys.path.append(directory)

        for filename in os.listdir(directory):
            if filename.endswith(".py") and not filename.startswith("__"):
                module_name = filename[:-3]
                try:
                    if is_internal:
                        # Internal Import (tess_cli.skills.xyz)
                        module_path = f"tess_cli.skills.{module_name}"
                        module = importlib.import_module(module_path)
                    else:
                        file_path = os.path.join(directory, filename)
                        spec_name = f"tess_user_plugin_{abs(hash(file_path))}_{module_name}"
                        spec = importlib.util.spec_from_file_location(spec_name, file_path)
                        if spec is None or spec.loader is None:
                            continue
                        module = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(module)
                    
                    # Inspect for BaseSkill subclasses
                    for name, obj in inspect.getmembers(module):
                        if (inspect.isclass(obj) and 
                            issubclass(obj, BaseSkill) and 
                            obj is not BaseSkill):
                            
                            try:
                                skill_instance = obj(brain=self.brain)
                                self._register_skill(skill_instance)
                                loaded_count += 1
                                logger.info(f"✅ Loaded Skill: {skill_instance.name} ({'Internal' if is_internal else 'User'})")
                            except Exception as e:
                                logger.error(f"Failed to instantiate {name}: {e}")

                except Exception as e:
                    logger.warning(f"⚠️ Could not load module {module_name}: {e}")
                    
        return loaded_count

    def _register_skill(self, skill: BaseSkill):
        """Maps intents to the skill instance after validating plugin metadata."""
        risk = getattr(skill, "risk_level", "read")
        if risk not in VALID_RISK_LEVELS:
            raise ValueError(f"Invalid risk_level '{risk}' on skill '{skill.name}'. Must be one of {VALID_RISK_LEVELS}.")
        timeout = float(getattr(skill, "timeout_seconds", 30.0))
        if timeout <= 0:
            raise ValueError(f"Invalid timeout_seconds '{timeout}' on skill '{skill.name}'. Must be > 0.")

        self.skills[skill.name] = skill
        
        for intent in skill.intents:
            if intent in self.registry:
                logger.warning(f"⚠️ Conflict! Intent '{intent}' already handled by another skill. Overwriting with {skill.name}.")
            
            self.registry[intent] = skill

    def get_tool_definitions(self) -> list[dict]:
        """Return structured tool specifications for all loaded skills."""
        return [skill.to_tool_spec() for skill in self.skills.values()]
