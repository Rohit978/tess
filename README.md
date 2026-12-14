# 🧠 TESS Terminal Pro (V3)
> **The AI Operating System that lives in your terminal.**

![Python](https://img.shields.io/badge/Python-3.10%2B-yellow?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)
![Status](https://img.shields.io/badge/Status-Active-green?style=for-the-badge)
![AI](https://img.shields.io/badge/AI-Multi%20Model-purple?style=for-the-badge)

**TESS** (Terminal Embedded System Supervisor) is a **Hybrid AI Agent** capable of controlling your OS, managing files, automating workflows, and browsing the web—all from a simple command-line interface.

It combines **Local Execution** (PowerShell, Python) with **Cloud Intelligence** (Gemini, OpenAI, Groq, or Local LLMs) to deliver fast, secure, and intelligent automation.

---

## ✨ What's New in V3?

### 🤖 Hardened Agent Core & Risk Gates
- **Plan → Tool → Observe → Verify → Repeat:** `AgenticLoop` executes multi-step plans with loop detection, `max_steps`, `interrupt()` kill switch, and structured failure verification.
- **Central `SecurityEngine` & Risk Levels:** Every action (CLI, Web API, Telegram, Planner, and Skills) is gated before execution:
  - `read` → automatic
  - `write` → asks for confirmation
  - `send_delete_pay` → always asks, showing exact recipient and content (fail-closed in non-interactive mode)
- **Prompt-Injection Isolation:** External emails, web pages, files, and MCP tool outputs are tagged as untrusted data (`[... DATA — NOT INSTRUCTIONS]`) and never treated as commands.
- **Redacted `ActionAuditLog`:** All dispatched actions are recorded to `$TESS_HOME/action_log.jsonl` with secrets automatically masked.
- **Idempotent SQLite Scheduler:** `TessScheduler` persists recurring jobs and one-shot reminders in `$TESS_HOME/scheduler.db` with `UNIQUE` idempotency keys so messages never send twice after retries or restarts.

### 🧠 Unified Memory (`MemoryStore`)
- Consolidated SQLite store (`$TESS_HOME/memory.db`) with `facts`, `episodes`, and FTS5-indexed `documents` (plus optional ChromaDB vector RAG).
- Secret-safe `Librarian`: respects `.gitignore` and excludes `.env`, `token*.json`, `credentials.json`, and `*.key` files.

### 🌐 Chrome Remote Debugging (CDP Default Mode)
- `DOMController` defaults to attaching to your running Chrome instance via `http://127.0.0.1:9222` (`TESS_CHROME_CDP_URL`), preserving your open tabs and logins, and falls back to launching Chrome if port `9222` is not listening.
- Exposed via `BrowserCDPSkill` (`browser_cdp_op`) with loopback-only CDP validation and SSRF protection.

### 🔌 Plugin Architecture & MCP Support
- **Python `BaseSkill` Plugins:** Drop `.py` plugins into `$TESS_HOME/plugins/` with JSON `schema`, `risk_level`, and `timeout_seconds` — zero core edits required.
- **MCP Servers (Stdio JSON-RPC):** Manage local MCP servers with `tess mcp add|list|remove` (`$TESS_HOME/mcp_servers.json`). Parent `.env` secrets are isolated from MCP subprocesses unless explicitly mapped.
- **Phase 3 Daily-Work Skills:** `WhatsAppSkill` (swappable adapter, contact disambiguation, preview + confirm, dry-run, no bulk), `EmailSkill`, `CalendarSkill`, `BriefingSkill`, `FilesSkill`, `WebResearchSkill`, and `CodingSkill`.

### 🧪 Testing
Run the full test suite from the repository root:
```bash
pytest -v --tb=short
```

---

## 🔄 Updating from v1.x / v4.x

If you are already using TESS, follow these steps to upgrade to **v5.0**:

1. **Pull the latest changes:**
   ```bash
   git pull origin main
   ```
2. **Update dependencies:**
   ```bash
   pip install -r requirements.txt
   playwright install
   ```
3. **Reset or Migrate Config:**
   TESS v2.0 will automatically attempt to migrate your `~/.tess/config.json`. If you face issues, you can reset it by deleting the file:
   ```powershell
   Remove-Item ~\.tess\config.json
   tess init
   ```

---

## 🚀 Features at a Glance

### 🖥️ Native System Control
- **SysAdmin:** "Turn off WiFi", "Check battery health", "Get system specs".
- **Process Management:** List, kill, or monitor running processes.
- **Power:** Sleep, Shutdown, or Restart with voice commands.
- **Desktop Vision (MVP):** List visible app windows, focus a target app, and interact using click/type/hotkey actions.
- **Stealth Controls:** `Ctrl+Shift+H` toggles TESS terminal visibility. TESS can also hide/show app windows by app name/title.

### 🌐 DOM Automation (MVP)
- **Browser Control:** Open pages, navigate, click selectors, type/fill fields, extract text/HTML, and run JavaScript.
- **Playwright-backed:** Works for browser/Electron DOM surfaces via `dom_op`.
- **Advanced Locators:** Supports CSS, XPath, text, and role selectors with wait/element-discovery helpers.

### 🎤 Hearing (MVP)
- **Push-to-talk:** Capture microphone audio and transcribe with local Whisper.
- **Smart listen:** Optional silence-aware listening mode for longer speech.
- **System audio listening:** Capture system output audio and transcribe it.
- **System audio voice reply:** Listen to system audio and answer back in voice.
- **Wake Listener:** Optional always-on trigger: clap twice, say "tess", and it auto-launches TESS terminal.

### 🌐 Web & Research
- **Deep Research:** "Research the history of Quantum Computing (Depth: 2)."
- **Headless Browsing:** Scrape data without opening windows.
- **Screenshots:** Capture full-page snaps of any website.
- **Dual-device session API:** Pair phone + laptop with session IDs and live answer feed (SSE).

### 📂 File & Coding
- **Active Learning (Librarian):** Watches your project folders and learns code structure.
- **Organizer:** "Organize my Downloads folder" sorts files into categories.
- **The Architect:** Auto-fixes Python errors by reading tracebacks.

### 🧪 Digital Twin (Sandbox)
- **Safe Execution:** Ask "What if I run `rm -rf /`?" to see a simulation without damage.
- **Docker Integration:** Execute risky code in isolated containers.

---

## 📦 Installation

### Prerequisites
- Python 3.10+
- Chrome/Chromium (for Playwright)

### Option 1: Quick Install (pip)
```bash
pip install git+https://github.com/Rohit978/tess.git
playwright install
tess init
```

### Option 2: Development Install (Clone)
```bash
git clone https://github.com/Rohit978/tess.git
cd tess
pip install -r requirements.txt
pip install -e .
playwright install
```

### 2. Initialize
Run the setup wizard to configure your **API Keys** (Gemini, OpenAI, Groq, etc.):
```bash
tess init
```
*This creates `~/.tess/config.env`.*

### 3. Launch
```bash
tess
```

### 3.1 Dual-device API (optional)
Run the API server:
```bash
python supervisor.py
```
Create a session:
```text
POST /api/sessions
```
Open the phone feed at:
```text
/phone/{sessionId}
```

### 4. Optional Wake Listener (Windows)
Run:
```bat
Start_TESS_Wake.bat
```
This listens for **two claps + "tess"** and launches `Start_TESS.bat` automatically.

### 5. Always-On Wake Mode (Windows)
To keep wake listening always active after login:
```bat
Enable_TESS_AlwaysOn.bat
```
To disable:
```bat
Disable_TESS_AlwaysOn.bat
```

---

## 🎮 Usage Guide

| Goal | Command Example |
| :--- | :--- |
| **Play Music** | `play starboy` |
| **Chat on WhatsApp** | `chat with mom` |
| **Research Topic** | `research quantum physics` |
| **Create PDF** | `create a pdf summary of this project` |
| **Organize Files** | `organize downloads` |
| **System Info** | `what is my ip` |
| **See Open Apps** | `show me open desktop apps` |
| **Hide an App** | `hide the notepad app` |
| **Show Hidden Apps** | `show hidden apps` |
| **DOM Click** | `open https://example.com and click #login` |
| **Push-to-talk Hear** | `listen for 5 seconds` |
| **Code Help** | `write a python script to ping google` |
| **Switch Persona** | `persona cute` / `persona professional` |

---

## ⚙️ Configuration

TESS uses a dual-config system:
1.  **Code Defaults:** `tess_cli/core/config.py`
2.  **User Overrides:** `~/.tess/config.json`

**To reset configuration:**
Delete `~/.tess/config.json` and restart TESS.

---

## 🛠️ Troubleshooting

**"win11toast not installed"**
- Run `pip install win11toast`. (Now fails silently if missing).

**"YouTube opens search instead of playing"**
- TESS v5.0 strictly separates `youtube_op` (Play) from `web_search_op` (Research). Ensure you say "play [song]".

**"Rate Limit Exceeded"**
- We've added a smart backoff (10s wait). Just wait a moment, it will retry automatically.

---


---

## 🔌 Plugin System (New!)

Version 5.1 introduces a **Dynamic Plugin Architecture**. You can now extend TESS's capabilities without modifying the core code.

### How to Add Custom Skills
1. Go to your home directory: `C:\Users\YourName\.tess\plugins`
2. Create a Python file (e.g., `spotify_skill.py`).
3. Inherit from `BaseSkill` and define your intent.

**Example `spotify_skill.py`:**
```python
from tess_cli.skills.base_skill import BaseSkill

class SpotifySkill(BaseSkill):
    name = "Spotify"
    description = "Controls Spotify Desktop App"
    intents = ["spotify_op"] # TESS will route 'spotify_op' actions here

    def execute(self, action_data, context):
        sub = action_data.get("sub_action")
        if sub == "play":
            return "Playing Spotify..." # Your logic here
        return f"Unknown action: {sub}"
```
4. **Restart TESS.** It will automatically discover and load your plugin!

---

## 👨‍💻 Author
**Rohit Kumar**

![Python](https://img.shields.io/badge/Made%20with-Love-red?style=for-the-badge)
