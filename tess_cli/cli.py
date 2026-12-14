import sys
import os
import warnings
import time
import threading
import logging

# Suppress annoying warnings
warnings.filterwarnings("ignore", category=FutureWarning, module="google.api_core")
warnings.filterwarnings("ignore", message=".*google.generativeai.*")

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

logger = logging.getLogger("Main")


def _patch_windows_proactor_del():
    """Suppress CPython 3.10 Windows _ProactorBasePipeTransport.__del__ 'Event loop is closed' noise."""
    if sys.platform != "win32":
        return
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport
        from functools import wraps

        if getattr(_ProactorBasePipeTransport.__del__, "_tess_patched", False):
            return

        orig_del = _ProactorBasePipeTransport.__del__

        @wraps(orig_del)
        def _safe_del(self):
            try:
                orig_del(self)
            except RuntimeError as e:
                if "Event loop is closed" not in str(e):
                    raise

        _safe_del._tess_patched = True
        _ProactorBasePipeTransport.__del__ = _safe_del
    except Exception:
        pass


def _load_cli_dependencies():
    """Lazy-load heavy TESS components and skills so `--help` starts instantly."""
    global logger
    from .core.logger import setup_logger
    logger = setup_logger("Main")
    from .core.terminal_ui import (
        print_banner, boot_sequence, print_provider_info, print_ready, get_prompt,
        print_thinking, clear_thinking, print_tess_action, print_error,
        print_warning, print_success, print_info, print_goodbye, print_help,
        print_greeting, print_fact_learned, print_stats_dashboard, console
    )
    from .core.user_profile import UserProfile
    from .core.profile_manager import ProfileManager
    from .core.orchestrator import process_action
    from .core.executor import Executor
    from .core.config import Config
    from .core.security import SecurityEngine
    from .core.app_launcher import AppLauncher
    from .core.system_controller import SystemController
    from .core.desktop_vision import DesktopVisionController
    from .core.dom_controller import DOMController
    from .core.file_manager import FileManager
    from .core.knowledge_base import KnowledgeBase
    from .core.planner import Planner
    from .core.web_browser import WebBrowser
    from .core.task_registry import TaskRegistry
    from .core.whatsapp_client import WhatsAppClient
    from .core.youtube_client import YouTubeClient
    from .core.voice_client import VoiceClient
    from .core.organizer import Organizer
    from .core.google_client import GoogleClient
    from .core.coding_engine import CodingEngine
    from .core.coding_agent import CodingAgent
    from .core.command_indexer import CommandIndexer
    from .core.researcher import Researcher
    from .core.librarian import Librarian
    from .core.scheduler import TessScheduler
    from .core.guardian import Guardian
    from .core.sandbox import Sandbox
    from .core.ralph_loop import RalphOrchestrator
    from .core.terminal_visibility import TerminalVisibilityController
    from .skills.project_director import ProjectDirector
    from .skills.sysadmin import SysAdminSkill
    from .skills.pdf_skill import PDFSkill
    from .skills.presentation_skill import PresentationSkill
    globals().update(locals())

def start_telegram_bot(profiles, components, screencast=None):
    """Runs the Telegram Bot in a separate thread — completely silent."""
    import asyncio
    import gc

    # Silence ALL noise from this background thread
    warnings.filterwarnings("ignore", category=RuntimeWarning, message=".*coroutine.*was never awaited.*")
    warnings.filterwarnings("ignore", category=RuntimeWarning, message=".*Enable tracemalloc.*")

    # Mute telegram, httpx, and httpcore loggers so network errors never hit the terminal
    for noisy in ("telegram", "telegram.ext", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.CRITICAL)

    try:
        from .interfaces.telegram_bot import TessBot
        valid_comps = {k: v for k, v in components.items() if v is not None}

        bot = TessBot(
            profile_manager=profiles,
            launcher=valid_comps.get('launcher'),
            sys_ctrl=valid_comps.get('sys_ctrl'),
            file_mgr=valid_comps.get('file_mgr'),
            knowledge_db=valid_comps.get('knowledge_db'),
            planner=valid_comps.get('planner'),
            web_browser=valid_comps.get('web_search'),
            task_registry=valid_comps.get('task_registry'),
            whatsapp=valid_comps.get('whatsapp'),
            youtube_client=valid_comps.get('youtube_client'),
            executor=valid_comps.get('executor'),
            screencast=screencast
        )

        MAX_RETRIES = 3
        for attempt in range(1, MAX_RETRIES + 1):
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                bot.run()
                break
            except Exception as loop_e:
                err_str = str(loop_e).lower()
                logger.debug(f"Telegram Bot silent fail (attempt {attempt}/{MAX_RETRIES}): {loop_e}")
                
                if any(fatal in err_str for fatal in ["unauthorized", "invalid token", "loop is closed"]):
                    break

                if attempt >= MAX_RETRIES:
                    break

                time.sleep(min(10 * attempt, 60))
            finally:
                try:
                    pending = asyncio.all_tasks(loop)
                    for task in pending:
                        task.cancel()
                    if pending:
                        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                except Exception:
                    pass
                finally:
                    try:
                        loop.close()
                    except Exception:
                        pass
                gc.collect()

    except Exception:
        pass  # Silent — never pollute the terminal

def spawn_tess_server():
    """Checks if the TESS API port is open. If not, launches the server in a separate console window."""
    import socket
    import subprocess
    import sys
    
    # Check if port 8000 is occupied
    port_in_use = False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        # connect_ex returns 0 if connection was successful (port is in use)
        if s.connect_ex(('127.0.0.1', 8000)) == 0:
            port_in_use = True
            
    if not port_in_use:
        try:
            print("[TESS] Spawning TESS API Server in a new console window...")
            if sys.platform == "win32":
                # CREATE_NEW_CONSOLE = 0x00000010
                subprocess.Popen(
                    [sys.executable, "-m", "tess_cli.api.server"],
                    creationflags=subprocess.CREATE_NEW_CONSOLE
                )
            else:
                # Fallback for Linux/macOS
                subprocess.Popen(
                    [sys.executable, "-m", "tess_cli.api.server"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
        except Exception as e:
            logger.debug(f"Failed to spawn TESS API server in new console: {e}")


def spawn_tess_browser():
    """Launches the custom TESS Electron Browser shell in the background."""
    import os
    import subprocess
    import sys
    
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    browser_dir = os.path.join(project_root, "tess_browser")
    
    if os.path.exists(browser_dir):
        try:
            print("Launching TESS Browser Portal...")
            # On Windows, we use shell=True to run npm directly without absolute executable path resolution
            subprocess.Popen(
                ["npm", "start"],
                cwd=browser_dir,
                shell=(sys.platform == "win32"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        except Exception as e:
            logger.debug(f"Failed to spawn TESS Browser Portal: {e}")

def main():
    _patch_windows_proactor_del()
    if len(sys.argv) > 1 and sys.argv[1].lower() in ["-h", "--help", "help"]:
        print(
            "TESS Terminal Pro — Usage:\n"
            "  tess                 Launch interactive TESS assistant\n"
            "  tess init            Run interactive setup wizard\n"
            "  tess build [path]    Run Ralph autonomous builder\n"
            "  tess server | api    Launch TESS Web API & WebSocket server\n"
            "  tess eval            Run TESS regression eval harness\n"
            "  tess code [path]     Launch TESS Coding Agent\n"
            "  tess mcp <cmd>       Manage MCP servers (list|add|remove)\n"
            "  tess --help          Show this help message"
        )
        return

    # ── subcommand: tess mcp list|add|remove ────────────────────────────────
    if len(sys.argv) > 1 and sys.argv[1].lower() == "mcp":
        from .core.mcp_client import MCPRegistry
        registry = MCPRegistry()
        sub = sys.argv[2].lower() if len(sys.argv) > 2 else "list"
        if sub == "list":
            servers = registry.list_servers()
            if not servers:
                print("No MCP servers configured.")
            else:
                for name, cfg in servers.items():
                    print(f"- {name}: {cfg.get('command')} {' '.join(cfg.get('args', []))} [risk={cfg.get('risk_level', 'write')}]")
            return
        if sub == "add":
            rest = sys.argv[3:]
            risk = "write"
            if "--risk" in rest:
                idx = rest.index("--risk")
                if idx + 1 < len(rest):
                    risk = rest[idx + 1]
                    rest = rest[:idx] + rest[idx + 2:]
            if len(rest) < 2:
                print("Usage: tess mcp add <name> <command> [args...] [--risk read|write|send_delete_pay]")
                return
            name, cmd, *args = rest
            registry.add_server(name, cmd, args=args, risk_level=risk)
            print(f"Added MCP server '{name}' ({cmd}) [risk={risk}].")
            return
        if sub == "remove":
            if len(sys.argv) < 4:
                print("Usage: tess mcp remove <name>")
                return
            removed = registry.remove_server(sys.argv[3])
            print(f"Removed MCP server '{sys.argv[3]}'." if removed else f"MCP server '{sys.argv[3]}' not found.")
            return
        print("Usage: tess mcp <list|add|remove>")
        return

    # ── subcommand: tess init ─────────────────────────────────────────────────
    if len(sys.argv) > 1 and sys.argv[1].lower() == "init":
        from .core.setup_wizard import SetupWizard
        SetupWizard().run()
        return

    # ── subcommand: tess build [path] (Ralph autonomous builder) ─────────────
    if len(sys.argv) > 1 and sys.argv[1].lower() == "build":
        _load_cli_dependencies()
        target_dir = sys.argv[2] if len(sys.argv) > 2 else "."
        print_banner()
        print_info(f"Initializing TESS Ralph Builder in {target_dir}")
        try:
            user_profile = UserProfile()
            profiles = ProfileManager()
            brain = profiles.get_brain("terminal_user")
            brain.personality = user_profile.personality
            coding_engine = CodingEngine(brain)
            ralph = RalphOrchestrator(coding_engine)
            ralph.run_loop(target_dir)
        except Exception as e:
            print_error(f"Ralph Build Loop crashed: {e}")
            logger.error(e, exc_info=True)
        return

    # ── subcommand: tess server / tess api ───────────────────────────────────
    if len(sys.argv) > 1 and sys.argv[1].lower() in ["server", "api"]:
        import uvicorn
        from .api.server import app
        print("[TESS] Launching TESS Web API & WebSocket Server on http://localhost:8000...")
        uvicorn.run(app, host="0.0.0.0", port=8000)
        return

    # ── subcommand: tess eval ─────────────────────────────────────────────────
    if len(sys.argv) > 1 and sys.argv[1].lower() == "eval":
        _load_cli_dependencies()
        print_banner()
        print_info("Running TESS regression eval harness...")
        try:
            from .core.eval_harness import run_regression_suite, print_regression_summary
            summary = run_regression_suite()
            print_regression_summary(summary)
        except Exception as e:
            print_error(f"Eval Harness crashed: {e}")
            logger.error(e, exc_info=True)
        return

    # ── subcommand: tess code [path] — separate coding agent (Claude Code style) ──
    if len(sys.argv) > 1 and sys.argv[1].lower() in ["code", "coding"]:
        _load_cli_dependencies()
        target_dir = sys.argv[2] if len(sys.argv) > 2 and os.path.isdir(sys.argv[2]) else "."
        print_banner()
        print_info("TESS Coding Agent — type your task, 'exit' to quit.")
        try:
            user_profile = UserProfile()
            profiles = ProfileManager()
            brain = profiles.get_brain("terminal_user")
            brain.personality = user_profile.personality
            agent = CodingAgent(brain, workspace_path=target_dir)
            agent.start()
        except Exception as e:
            print_error(f"Coding Agent crashed: {e}")
            logger.error(e, exc_info=True)
        return

    # ── DEFAULT: tess — normal terminal assistant loop ────────────────────────
    _run_general_assistant()
    return


def _run_general_assistant():

    """The original full-featured general assistant loop (tess chat)."""
    _load_cli_dependencies()
    print_banner()

    # Core Initialization
    try:
        user_profile = UserProfile()
        knowledge_db = KnowledgeBase() if Config.is_module_enabled("memory") else None
        profiles = ProfileManager(knowledge_db=knowledge_db)
        executor = Executor(safe_mode=Config.SAFE_MODE)
        security = SecurityEngine(level=Config.get_security_level())

        brain = profiles.get_brain("terminal_user")
        brain.personality = user_profile.personality
        brain.history[0]["content"] = Config.get_system_prompt(user_profile.personality)
    except Exception as e:
        print_error(f"Core initialization failed: {e}")
        sys.exit(1)

    # Component Registration
    terminal_visibility = None
    comps = {
        'brain': brain,
        'executor': executor,
        'security': security,
        'launcher': AppLauncher(),
        'sys_ctrl': SystemController(),
        'desktop_vision': DesktopVisionController(),
        'dom_controller': DOMController(),
        'file_mgr': FileManager(),
        'task_registry': TaskRegistry(),
        'sysadmin': SysAdminSkill(),
        'command_indexer': CommandIndexer(knowledge_db),
        'knowledge_db': knowledge_db,
        'user_profile': user_profile
    }

    try:
        terminal_visibility = TerminalVisibilityController()
        terminal_visibility.start()
        comps['terminal_visibility'] = terminal_visibility
        print_info("Hotkey enabled: Ctrl+Shift+H toggles TESS terminal visibility.")
    except Exception as e:
        logger.warning(f"Terminal visibility hotkey unavailable: {e}")

    # Conditional Features
    if Config.is_module_enabled("web_search"):
        web_browser = WebBrowser()
        comps['web_search'] = web_browser
        comps['researcher'] = Researcher(brain, knowledge_db, web_browser)
    
    if Config.is_module_enabled("coding"):
        comps['coding_engine'] = CodingEngine(brain)
        comps['coding_agent'] = CodingAgent(brain)

    if Config.is_module_enabled("planner"):
        comps['planner'] = Planner(brain)

    if Config.is_module_enabled("whatsapp"):
        vc = VoiceClient(model_size="base")
        comps['whatsapp'] = WhatsAppClient(brain, voice_client=vc)
        comps['voice_client'] = vc

    if "voice_client" not in comps:
        comps['voice_client'] = VoiceClient(model_size="base")

    if Config.is_module_enabled("media"): 
        comps['youtube_client'] = YouTubeClient(headless=False)

    if Config.is_module_enabled("file_organizer"):
        comps['organizer'] = Organizer(brain)

    if Config.is_module_enabled("gmail") or Config.is_module_enabled("calendar"):
        comps['google_client'] = GoogleClient()

    # Skills (Legacy & Plugins)
    comps['pdf_skill'] = PDFSkill(brain)
    comps['presentation_skill'] = PresentationSkill(brain)
    comps['director'] = ProjectDirector(brain)
    
    # Dynamic Plugin Loader
    from .core.skill_loader import SkillLoader
    skill_loader = SkillLoader(brain, load_mcp=True)
    skill_registry = skill_loader.load_skills()
    comps['skill_registry'] = skill_registry
    
    # Add loaded skills to comps for access if needed (optional)
    # comps.update(skill_loader.skills)

    # Missing Skills Added
    try:
        from .skills.trip_planner import TripPlannerSkill
        if Config.is_module_enabled("trip_planner"):
            comps['trip_planner'] = TripPlannerSkill(brain)
    except Exception as e:
        logger.warning(f"TripPlannerSkill unavailable: {e}")

    try:
        from .skills.converter import FileConverter
        if Config.is_module_enabled("file_converter"):
            comps['converter'] = FileConverter()
    except Exception as e:
        logger.warning(f"FileConverter unavailable: {e}")

    try:
        from .core.skill_manager import SkillManager
        if Config.is_module_enabled("skills"): # Legacy Skill Manager
            uid = user_profile.name or "default"
            comps['skill_manager'] = SkillManager(user_id=uid)
    except Exception as e:
        logger.warning(f"SkillManager unavailable: {e}")

    # Local Design Skills
    try:
        from .skills.design_genius import DesignGenius
        comps['design_genius'] = DesignGenius(brain)
    except Exception as e:
        logger.warning(f"DesignGenius unavailable: {e}")

    # Background Services
    if Config._data.get("integrations", {}).get("librarian", {}).get("enabled", False):
        path = Config._data["integrations"]["librarian"].get("watch_path", os.getcwd())
        Librarian(knowledge_db, watch_path=path).start()
        print_info("Librarian active.")

    TessScheduler(brain=brain).start()

    # Start Visual Timeline (every 60 seconds)
    timeline = None
    try:
        from .core.visual_timeline import VisualTimelineTracker
        timeline = VisualTimelineTracker(brain, knowledge_db)
        timeline.start()
        print_info("Visual Timeline active.")
    except Exception as e:
        logger.error(f"Failed to start Visual Timeline: {e}")

    if Config.TELEGRAM_BOT_TOKEN:
        print_info("Starting Telegram Bot...")
        # Get Screencast from loader if available
        screencast_skill = skill_loader.skills.get('Screencast')
        threading.Thread(target=start_telegram_bot, args=(profiles, comps, screencast_skill), daemon=True).start()

    # Experimental
    if Config.is_module_enabled("privacy_aura"):
        comps['guardian'] = Guardian(comps['sys_ctrl'])
        
    if Config.is_module_enabled("digital_twin"):
        comps['sandbox'] = Sandbox(brain)

    # Boot Sequence
    boot_sequence(comps, Config._data)
    print_provider_info(Config.LLM_PROVIDER, Config.LLM_MODEL)
    print_ready()

    # Main Loop
    try:
        while True:
            try:
                user_input = console.input(get_prompt()).strip()
                if not user_input: continue
                
                # System Commands
                if user_input.lower() in ["exit", "quit"]:
                    user_profile.save()
                    break
                    
                if user_input.lower() == "help":
                    print_help()
                    continue

                if user_input.lower() == "status":
                    boot_sequence(comps, Config._data)
                    continue

                # Persona
                if user_input.lower().startswith("persona "):
                    target = user_input[8:].strip().lower()
                    if target in Config.PERSONALITY_PROMPTS:
                        brain.personality = target
                        brain.history[0]["content"] = Config.get_system_prompt(target)
                        print_success(f"Persona: {target.upper()}")
                    continue

                # Director Mode
                if user_input.lower().startswith("director:"):
                    comps['director'].loop(user_input[9:].strip())
                    continue

                # Coding Mode
                if user_input.lower().startswith("code"):
                    agent = comps.get('coding_agent')
                    if agent:
                        path = user_input[4:].strip() or os.getcwd()
                        agent.start(path)
                    else:
                        print_warning("Coding module not enabled. Run 'tess init' to configure.")
                    continue

                # Agent Loop
                from .core.agent_loop import AgenticLoop
                AgenticLoop(brain, comps).run(user_input)
                
                user_profile.track_command("agent_task")

            except KeyboardInterrupt:
                break
            except Exception as e:
                print_error(f"Error: {e}")
                logger.error(e, exc_info=True)
    finally:
        if 'brain' in locals() and brain:
            try:
                brain.summarize_and_save_session()
            except Exception as e:
                logger.error(f"Failed to summarize session on shutdown: {e}", exc_info=True)
        if 'timeline' in locals() and timeline:
            try:
                timeline.stop()
            except Exception as e:
                logger.error(f"Failed to stop Visual Timeline on shutdown: {e}")
        if terminal_visibility:
            terminal_visibility.stop()

    print_goodbye(user_profile.name)

if __name__ == "__main__":
    main()
