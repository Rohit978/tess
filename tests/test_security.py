import pytest
import os
import shutil
import tempfile
from tess_cli.core.security import SecurityEngine
from tess_cli.core.coding_tools import CodingTools
from tess_cli.core.executor import Executor
from tess_cli.core.coding_engine import CodingEngine

class DummyBrain:
    def request_completion(self, messages, json_mode=False, temperature=0.7):
        return None
    def _parse_json(self, text):
        return {}

def test_security_engine_blocks():
    engine = SecurityEngine(level="MEDIUM")
    
    # Execute commands
    assert engine.validate_action({"action": "execute_command", "command": "dir"})[0]
    assert not engine.validate_action({"action": "execute_command", "command": "rm -rf /"})[0]
    assert not engine.validate_action({"action": "execute_command", "command": "shutdown /s /t 0"})[0]
    assert not engine.validate_action({"action": "execute_command", "command": "format c:"})[0]
    assert not engine.validate_action({"action": "execute_command", "command": "reg delete HKLM\\Software"})[0]
    assert not engine.validate_action({"action": "execute_command", "command": "C:\\Windows\\System32\\cmd.exe"})[0]
    assert not engine.validate_action({"action": "execute_command", "command": "C:\\Users\\admin\\AppData\\Local\\Temp"})[0]

    # File ops
    assert engine.validate_action({"action": "file_op", "sub_action": "write", "path": "c:\\my_project\\src\\main.py"})[0]
    assert not engine.validate_action({"action": "file_op", "sub_action": "write", "path": "C:\\Windows\\System32\\evil.dll"})[0]
    assert not engine.validate_action({"action": "file_op", "sub_action": "write", "path": "C:\\Users\\admin\\AppData\\Local\\Temp"})[0]

def test_coding_tools_workspace_boundary():
    # Setup temporary directory as workspace root inside current working directory to bypass AppData block
    temp_dir = os.path.realpath(tempfile.mkdtemp(dir=os.getcwd()))
    try:
        tools = CodingTools(temp_dir)
        
        # Writing inside workspace
        in_path = os.path.join(temp_dir, "test.txt")
        res_in = tools.write_file(in_path, "hello")
        assert "Wrote" in res_in
        assert os.path.exists(in_path)
        
        # Writing outside workspace
        out_path = os.path.realpath(os.path.join(temp_dir, "..", "outside_test.txt"))
        res_out = tools.write_file(out_path, "hello")
        assert "Error: Cannot write outside" in res_out
        assert not os.path.exists(out_path)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

def test_coding_tools_security_engine_blocks():
    temp_dir = os.path.realpath(tempfile.mkdtemp(dir=os.getcwd()))
    try:
        tools = CodingTools(temp_dir)
        
        # Validate that dangerous commands are blocked inside CodingTools.run_command
        res_cmd = tools.run_command("rm -rf /")
        assert "Security Error" in res_cmd
        
        # Validate that sensitive path writes are blocked inside CodingTools.write_file
        sensitive_path = "C:\\Windows\\System32\\file.txt"
        res_write = tools.write_file(sensitive_path, "code")
        assert "Error" in res_write
        
        # Validate edit_file on sensitive path is blocked
        sensitive_edit = "C:\\Windows\\System32\\file.txt"
        res_edit = tools.edit_file(sensitive_edit, "search", "replace")
        assert "Error" in res_edit
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

def test_executor_security_engine_blocks():
    executor = Executor(safe_mode=False)
    res = executor.execute_command("rm -rf /")
    assert "Security Error" in res

def test_coding_engine_security_engine_blocks():
    engine = CodingEngine(DummyBrain(), "workspace_test")
    res = engine.test_project(custom_command="rm -rf /")
    assert "Security Error" in res
    shutil.rmtree(os.path.join(os.getcwd(), "workspace_test"), ignore_errors=True)

def test_desktop_vision_controller_import_safe(monkeypatch):
    # Ensure pyautogui is imported FIRST before we mock windll
    # This prevents pymsgbox from executing its win32-specific ctypes loading at import time
    try:
        import pyautogui
    except Exception:
        pass

    # Simulate non-Windows/WSL environment by mocking ctypes.windll
    class MockWindll:
        @property
        def user32(self):
            raise AttributeError("Mocked non-Windows system")
        @property
        def kernel32(self):
            raise AttributeError("Mocked non-Windows system")
            
    import ctypes
    monkeypatch.setattr(ctypes, "windll", MockWindll(), raising=False)
    
    from tess_cli.core.desktop_vision import DesktopVisionController
    controller = DesktopVisionController()
    assert controller._user32 is None
    assert controller.active_app().startswith("Error:")
