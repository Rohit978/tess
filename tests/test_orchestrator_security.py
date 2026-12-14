from types import SimpleNamespace
from tess_cli.core.orchestrator import ActionDispatcher, process_action
from tess_cli.core.security import SecurityEngine


class DummyBrain:
    def __init__(self):
        self.history = [{"role": "system", "content": "init"}]

    def update_history(self, role, content):
        self.history.append({"role": role, "content": content})


def test_dispatcher_blocks_dangerous_command_and_sensitive_read():
    brain = DummyBrain()
    dispatcher = ActionDispatcher({"security": SecurityEngine("MEDIUM")}, brain)

    res1 = dispatcher.dispatch({"action": "execute_command", "command": "Remove-Item -Recurse -Force C:\\data"})
    assert "Security Error" in res1

    res2 = dispatcher.dispatch({"action": "system_control", "sub_action": "shutdown"})
    assert "Security Error" in res2

    res3 = dispatcher.dispatch({"action": "file_op", "sub_action": "read", "path": "C:\\proj\\.env"})
    assert "Security Error" in res3


def test_dispatcher_blocks_dangerous_planner_step():
    class FakePlanner:
        def create_plan(self, goal):
            return [
                {"action": "reply_op", "content": "step 1 ok", "reason": "greet"},
                {"action": "execute_command", "command": "rm -rf /", "reason": "bad step"},
            ]

    brain = DummyBrain()
    dispatcher = ActionDispatcher(
        {"planner": FakePlanner(), "security": SecurityEngine("MEDIUM")},
        brain,
    )
    res = dispatcher.dispatch({"action": "planner_op", "goal": "test"})
    assert "Security Error" in res


def test_vault_op_get_redacts_secret_from_history():
    class FakeVault:
        def get_secret(self, key):
            return "super_secret_token_value"

    brain = DummyBrain()
    res = process_action(
        {"action": "vault_op", "sub_action": "get", "key": "api_key"},
        {"vault": FakeVault(), "security": SecurityEngine("MEDIUM")},
        brain,
    )
    assert "super_secret_token_value" not in res
    assert "redacted" in res.lower()
    assert all("super_secret_token_value" not in m["content"] for m in brain.history)


def test_gmail_and_calendar_key_aliases():
    calls = []

    class FakeGoogleClient:
        def send_email(self, to, subject, body):
            calls.append(("email", to, subject, body))
            return "sent"

        def create_event(self, summary, start_time, duration_minutes=60):
            calls.append(("cal", summary, start_time, duration_minutes))
            return "created"

    brain = DummyBrain()
    dispatcher = ActionDispatcher(
        {
            "google_client": FakeGoogleClient(),
            "security": SecurityEngine("MEDIUM"),
            "confirm_fn": lambda *_: True,
        },
        brain,
    )
    dispatcher.dispatch({"action": "gmail_op", "sub_action": "send", "to": "a@b.com", "subject": "Hi", "body": "Yo"})
    dispatcher.dispatch({"action": "calendar_op", "sub_action": "create", "summary": "Sync", "start": "2026-12-15T10:00:00"})
    assert calls[0] == ("email", "a@b.com", "Hi", "Yo")
    assert calls[1] == ("cal", "Sync", "2026-12-15T10:00:00", 60)


def test_run_skill_and_teach_skill_handlers():
    class FakeSkillManager:
        def get_skill(self, name):
            return {"steps": [{"action": "reply_op", "content": "macro ran"}]}

        def learn_skill(self, name, goal, planner):
            return f"Learned {name} via {type(planner).__name__}"

    class FakePlanner:
        pass

    brain = DummyBrain()
    dispatcher = ActionDispatcher(
        {"skill_manager": FakeSkillManager(), "planner": FakePlanner(), "security": SecurityEngine("MEDIUM")},
        brain,
    )
    run_res = dispatcher.dispatch({"action": "run_skill", "name": "daily"})
    assert "Replied: macro ran" in run_res

    teach_res = dispatcher.dispatch({"action": "teach_skill", "name": "daily", "goal": "say hi"})
    assert "Learned daily via FakePlanner" in teach_res


def test_telegram_bot_authorization_gate(monkeypatch):
    from tess_cli.core.config import Config
    from tess_cli.interfaces.telegram_bot import TessBot

    monkeypatch.setattr(Config, "TELEGRAM_BOT_TOKEN", "dummy_token", raising=False)
    monkeypatch.setattr(Config, "TELEGRAM_ALLOWED_USER_ID", "12345", raising=False)

    bot = TessBot(
        profile_manager=None,
        launcher=None,
        sys_ctrl=None,
        file_mgr=None,
        knowledge_db=None,
        planner=None,
        web_browser=None,
        task_registry=None,
        whatsapp=None,
        youtube_client=None,
        executor=None,
    )
    assert bot._is_authorized(SimpleNamespace(effective_user=SimpleNamespace(id=12345))) is True
    assert bot._is_authorized(SimpleNamespace(effective_user=SimpleNamespace(id=99999))) is False
    assert "web_search" in bot.components
    assert "security" in bot.components
