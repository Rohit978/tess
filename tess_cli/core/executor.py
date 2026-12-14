import subprocess
import os
import sys

class Executor:
    """Shell command execution with safety rails."""
    def __init__(self, safe_mode=True):
        self.safe_mode = safe_mode

    def execute_command(self, command, allow_noninteractive=False):
        if not command: return "ERROR: Empty command."

        # Security validation
        from .security import SecurityEngine
        from .config import Config
        security = SecurityEngine(level=Config.get_security_level())
        is_safe, reason = security.validate_action({
            "action": "execute_command",
            "command": command
        })
        if not is_safe:
            return f"Security Error: Command execution blocked. Reason: {reason}"

        print(f"\n[TESS] > {command}")

        # Check if the command might require Administrator privileges on Windows
        if sys.platform == "win32":
            cmd_lower = (command or "").lower()
            admin_keywords = [
                "stop-service", "start-service", "restart-service", 
                "enable-netadapter", "disable-netadapter", "set-executionpolicy", 
                "netsh", "dism", "sfc", "net stop", "net start", "sc.exe"
            ]
            if any(k in cmd_lower for k in admin_keywords):
                import ctypes
                try:
                    is_elevated = ctypes.windll.shell32.IsUserAnAdmin() != 0
                except Exception:
                    is_elevated = False
                if not is_elevated:
                    print("[TESS WARNING] This command might require Administrative privileges, but TESS is not running in an elevated terminal. Run TESS in an Admin Terminal if this command fails.")

        if self.safe_mode:
            if sys.stdin.isatty():
                confirm = input("Run? (Y/n): ").strip().lower()
                if confirm not in ['y', 'yes', 'ok', '']:
                    return "Cancelled."
            elif not allow_noninteractive:
                return "Security Error: Command execution blocked in non-interactive safe_mode."

        try:
            # Always route through PowerShell as an argv list (shell=False).
            # This prevents semicolon/pipe injection from LLM-generated strings.
            # -EncodedCommand is NOT used here to keep output readable.
            full_cmd = [
                "powershell", "-NoProfile", "-NonInteractive",
                "-ExecutionPolicy", "Bypass",
                "-Command", command
            ]

            res = subprocess.run(
                full_cmd,
                shell=False,        # Never shell=True — prevents injection
                capture_output=True,
                text=True,
                cwd=os.getcwd(),
                timeout=60
            )

            return res.stdout + (f"\n[STDERR]: {res.stderr}" if res.stderr else "")

        except subprocess.TimeoutExpired:
            return "Exec Failed: Command timed out after 60 seconds."
        except Exception as e:
            return f"Exec Failed: {e}"
