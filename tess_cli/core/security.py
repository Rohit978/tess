from .logger import setup_logger
import re
import os
import sys

logger = setup_logger("SecurityEngine")

class SecurityEngine:
    """
    The Guardian: Validates actions before execution.
    Prevents accidental system destruction or unauthorized access.
    """
    def __init__(self, level="MEDIUM"):
        self.level = level.upper() # HIGH, MEDIUM, LOW
        
        # Dangerous Commands Blacklist (Regex)
        self.dangerous_patterns = [
            r"rm\s+-rf",                # Unix destroy
            r"del\s+/s",                # Windows destroy recursive
            r"format\s+[c-z]:",         # Format drive
            r"rd\s+/s",                 # Remove directory recursive
            r"net\s+user",              # Network user manipulation
            r"shutdown",                # Shutdown command
            r"taskkill",                # Task killing (unless specific)
            r"reg\s+delete",            # Registry deletion
            r"remove-item.*-recurse",   # PowerShell recursive delete
            r"stop-computer",           # PowerShell shutdown
            r"restart-computer",        # PowerShell reboot
            r"invoke-expression",       # PowerShell dynamic eval
            r"\biex\b",                 # PowerShell iex alias
            r"-encodedcommand",         # PowerShell encoded payload
            r"(?:^|\s)-enc(?:\s|$)",    # PowerShell -enc shorthand
            r"invoke-webrequest.*\|.*iex",
            r"irm\s+.*\|\s*iex",
            r"clear-eventlog",
        ]
        
        # Sensitive Paths Blacklist
        self.sensitive_paths = [
            "C:\\Windows",
            "C:\\Program Files",
            "System32",
        ]
        self.sensitive_path_pattern_appdata = re.compile(r"C:\\Users\\[^\\]+\\AppData", re.IGNORECASE)
        self.secret_path_patterns = [
            re.compile(r"(?:^|[/\\])\.env(?:\.[^/\\]+)?$", re.IGNORECASE),
            re.compile(r"[/\\]\.tess[/\\]", re.IGNORECASE),
            re.compile(r"(?:^|[/\\])\.tess[/\\]?", re.IGNORECASE),
            re.compile(r"(?:^|[/\\])credentials\.json$", re.IGNORECASE),
            re.compile(r"(?:^|[/\\])token[^/\\]*\.json$", re.IGNORECASE),
            re.compile(r"[/\\]\.ssh(?:[/\\]|$)", re.IGNORECASE),
            re.compile(r"(?:^|[/\\])vault\.json\.enc$", re.IGNORECASE),
            re.compile(r"(?:^|[/\\])\.key$", re.IGNORECASE),
        ]
        self.env_sensitive_patterns = [
            re.compile(r"\$env:(?:appdata|localappdata|windir|systemroot|userprofile)\b", re.IGNORECASE),
            re.compile(r"%(?:appdata|localappdata|windir|systemroot)%", re.IGNORECASE),
        ]

    def _is_sensitive_or_secret_path(self, path_str, check_system=True, check_secrets=True):
        if not path_str:
            return None
        raw = str(path_str)
        try:
            resolved = os.path.realpath(raw)
        except Exception:
            resolved = os.path.normpath(raw)
        candidates = [raw, os.path.normpath(raw), resolved]

        if check_system:
            for cand in candidates:
                cand_low = cand.lower()
                for sp in self.sensitive_paths:
                    if os.path.normpath(sp).lower() in cand_low:
                        return f"Sensitive Path: {sp}"
                if self.sensitive_path_pattern_appdata.search(cand):
                    return "Sensitive Path: AppData"
                for pat in self.env_sensitive_patterns:
                    if pat.search(cand):
                        return "Sensitive Path (env var)"

        if check_secrets:
            for cand in candidates:
                for pat in self.secret_path_patterns:
                    if pat.search(cand):
                        return "Protected Secret/Credential Path"
        return None

    def classify_risk(self, action_dict):
        """
        Classify an action into 'read', 'write', or 'send_delete_pay'.
        """
        action = str(action_dict.get("action", "")).lower()
        sub = str(action_dict.get("sub_action", "")).lower()

        if action == "gmail_op" and sub == "send":
            return "send_delete_pay"
        if action == "whatsapp_op" and sub in ("send", "reply", "call", "auto_reply"):
            return "send_delete_pay"
        if action == "calendar_op" and sub == "delete":
            return "send_delete_pay"
        if action == "file_op" and sub == "delete":
            return "send_delete_pay"
        if action == "vault_op" and sub == "delete":
            return "send_delete_pay"
        if action == "git_op" and sub == "push":
            return "send_delete_pay"
        if action == "system_control" and sub in ("shutdown", "restart", "reboot"):
            return "send_delete_pay"

        if action == "execute_command":
            return "write"
        if action == "file_op" and sub in ("write", "patch"):
            return "write"
        if action == "code_op" and sub in ("write", "execute", "test", "scaffold"):
            return "write"
        if action == "calendar_op" and sub == "create":
            return "write"
        if action == "git_op" and sub in ("commit", "add", "pull"):
            return "write"
        if action == "pdf_op" and sub in ("merge", "split", "replace_text", "create"):
            return "write"
        if action == "vault_op" and sub == "store":
            return "write"

        return "read"

    def validate_action(self, action_dict):
        """
        Validates a TESS action.
        Returns: (is_safe: bool, reason: str)
        """
        action_type = action_dict.get("action")
        
        # 1. Execute Command Validation
        if action_type == "execute_command":
            cmd = str(action_dict.get("command", "")).lower()
            
            # Check Dangerous Patterns
            for pattern in self.dangerous_patterns:
                if re.search(pattern, cmd):
                    return False, f"Blocked Dangerous Command Pattern: {pattern}"
            
            # Check Sensitive Paths
            for path in self.sensitive_paths:
                if os.path.normpath(path).lower() in os.path.normpath(cmd).lower():
                    return False, f"Blocked Access to Sensitive Path: {path}"
            if self.sensitive_path_pattern_appdata.search(cmd):
                return False, "Blocked Access to Sensitive Path: AppData"
            for pat in self.env_sensitive_patterns:
                if pat.search(cmd):
                    return False, "Blocked Access to Sensitive Path (env var)"
            for pat in self.secret_path_patterns:
                if pat.search(cmd):
                    return False, "Blocked Access to Protected Secret/Credential Path"
            
            # High Security: Block significant file modifications
            if self.level == "HIGH" and any(x in cmd for x in [">", ">>", "write", "set-content"]):
                 return False, "High Security Mode blocks file writes."

        # 2. File Operation Validation
        elif action_type == "file_op":
            sub_action = str(action_dict.get("sub_action", "")).lower()
            path = action_dict.get("path", "")
            
            if sub_action in ["write", "patch", "delete"]:
                hit = self._is_sensitive_or_secret_path(path, check_system=True, check_secrets=True)
                if hit:
                    return False, f"Blocked {sub_action} on {hit}"
            elif sub_action in ["read", "list", ""]:
                hit = self._is_sensitive_or_secret_path(path, check_system=False, check_secrets=True)
                if hit:
                    return False, f"Blocked {sub_action or 'access'} on {hit}"

        # 3. System Control Validation
        elif action_type == "system_control":
            sub_action = str(action_dict.get("sub_action", "")).lower()
            if sub_action in ("shutdown", "restart", "reboot"):
                return False, f"Blocked Dangerous System Control: {sub_action}"

        # 4. Code Operation Validation
        elif action_type == "code_op":
            sub_action = str(action_dict.get("sub_action", "")).lower()
            target_path = action_dict.get("path") or action_dict.get("filename") or ""
            if sub_action in ("write", "execute", "test", "scaffold") and target_path:
                hit = self._is_sensitive_or_secret_path(target_path, check_system=True, check_secrets=True)
                if hit:
                    return False, f"Blocked code_op({sub_action}) on {hit}"
            if sub_action == "test" and action_dict.get("command"):
                cmd = str(action_dict.get("command", "")).lower()
                for pattern in self.dangerous_patterns:
                    if re.search(pattern, cmd):
                        return False, f"Blocked Dangerous Test Command Pattern: {pattern}"
             
        # Default: Safe
        return True, "Action Permitted"

    def format_confirmation_prompt(self, action_dict, skill=None):
        """Build a clear human-readable confirmation preview for write/send_delete_pay actions."""
        if skill is not None and hasattr(skill, "describe_confirmation"):
            return skill.describe_confirmation(action_dict)

        action = str(action_dict.get("action", "unknown"))
        sub = str(action_dict.get("sub_action", "")).strip()
        risk = getattr(skill, "risk_level", None) or self.classify_risk(action_dict)
        recipient = (
            action_dict.get("to_email")
            or action_dict.get("to")
            or action_dict.get("contact")
            or action_dict.get("recipient")
        )
        content = action_dict.get("body") or action_dict.get("message") or action_dict.get("content")
        target = action_dict.get("path") or action_dict.get("event_id") or action_dict.get("command")

        parts = [f"[{risk.upper()}] {action}" + (f"({sub})" if sub else "")]
        if recipient:
            parts.append(f"Recipient: {recipient}")
        if action_dict.get("subject"):
            parts.append(f"Subject: {action_dict.get('subject')}")
        if content:
            parts.append(f"Content: {content}")
        if target and not content:
            parts.append(f"Target: {target}")
        return " | ".join(parts)

    def authorize_action(self, action_dict, skill=None, confirm_fn=None):
        """
        Validate safety and enforce risk-level confirmation gates:
          - read: automatic
          - write: ask
          - send_delete_pay: always ask (with exact recipient & content)
        Returns: (approved: bool, risk_level: str, reason: str)
        """
        risk = getattr(skill, "risk_level", None) or self.classify_risk(action_dict)
        is_safe, reason = self.validate_action(action_dict)
        if not is_safe:
            return False, risk, reason

        if risk == "read":
            return True, "read", "Auto-approved (read)"

        prompt = self.format_confirmation_prompt(action_dict, skill=skill)
        if confirm_fn is not None:
            approved = bool(confirm_fn(prompt, risk, action_dict))
            return approved, risk, "Approved by user" if approved else f"Denied by user ({risk})"

        if sys.stdin.isatty():
            ans = input(f"\n{prompt}\nApprove? (y/N): ").strip().lower()
            approved = ans in ("y", "yes")
            return approved, risk, "Approved by user" if approved else f"Denied by user ({risk})"

        return False, risk, f"Confirmation required for {risk} action in non-interactive mode"

    def set_level(self, level):
        self.level = level.upper()
        logger.info(f"Security Level set to {self.level}")
