
from abc import ABC, abstractmethod

VALID_RISK_LEVELS = ("read", "write", "send_delete_pay")

_JSON_TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}


class BaseSkill(ABC):
    """
    Abstract Base Class for all TESS Skills.
    
    If you want to add a new ability to TESS, inherit from this class.
    Define which 'intents' (action types) you handle, and implement execute().
    """
    
    name: str = "base_skill"
    description: str = "Description of what this skill does."
    
    # List of action types this skill handles (e.g. ['broadcast_op', 'spotify_op'])
    intents: list[str] = []
    schema: dict = {"type": "object", "properties": {}, "required": []}
    risk_level: str = "read"
    timeout_seconds: float = 30.0

    def __init__(self, brain=None, config=None):
        """
        Initialize the skill. 
        Args:
            brain: The Brain instance (for LLM access).
            config: Optional config dict.
        """
        self.brain = brain
        self.config = config or {}

    def validate_input(self, action_data: dict) -> tuple[bool, str]:
        """Validate action_data against this skill's JSON schema."""
        if not isinstance(action_data, dict):
            return False, "Action payload must be a dict."
        schema = self.schema or {}
        for req_key in schema.get("required", []):
            if req_key not in action_data or action_data[req_key] is None or action_data[req_key] == "":
                return False, f"Missing required field '{req_key}'."
        props = schema.get("properties", {})
        for key, spec in props.items():
            if key in action_data and action_data[key] is not None and isinstance(spec, dict):
                expected = spec.get("type")
                if expected in _JSON_TYPE_MAP:
                    py_type = _JSON_TYPE_MAP[expected]
                    val = action_data[key]
                    if expected == "integer" and isinstance(val, bool):
                        return False, f"Field '{key}' must be integer."
                    if expected == "number" and isinstance(val, bool):
                        return False, f"Field '{key}' must be number."
                    if not isinstance(val, py_type):
                        return False, f"Field '{key}' must be {expected}."
        return True, "Valid"

    def describe_confirmation(self, action_data: dict) -> str:
        """Human-readable preview shown before executing write/send_delete_pay skills."""
        recipient = (
            action_data.get("to_email")
            or action_data.get("to")
            or action_data.get("contact")
            or action_data.get("recipient")
        )
        content = action_data.get("body") or action_data.get("message") or action_data.get("content")
        parts = [f"Skill '{self.name}' ({self.risk_level})"]
        if recipient:
            parts.append(f"Recipient: {recipient}")
        if action_data.get("subject"):
            parts.append(f"Subject: {action_data.get('subject')}")
        if content:
            parts.append(f"Content: {content}")
        if action_data.get("path"):
            parts.append(f"Path: {action_data.get('path')}")
        return " | ".join(parts)

    def to_tool_spec(self) -> dict:
        """Return structured metadata for LLM tool discovery and validation."""
        return {
            "name": self.name,
            "description": self.description,
            "intents": list(self.intents),
            "schema": dict(self.schema or {}),
            "risk_level": self.risk_level,
            "timeout_seconds": float(self.timeout_seconds),
        }

    @abstractmethod
    def execute(self, action_data: dict, context: dict) -> str:
        """
        Execute the requested action.
        
        Args:
            action_data (dict): The full JSON action object from the LLM.
            context (dict): Additional runtime context (if needed).
            
        Returns:
            str: The result message to send back to the user/logs.
        """
        pass
