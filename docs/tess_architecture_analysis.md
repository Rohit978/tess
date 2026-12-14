# TESS Terminal Pro (v5.1) — Architecture and Logic Analysis

## 1. Executive Summary

**TESS** (Terminal Embedded System Supervisor) is a terminal-first, hybrid AI operating environment designed for native system automation, secure code writing, web scraping, and media control. It operates on a **Split-Brain Protocol** that splits reasoning from persistent cognitive layers, optimizing performance and token utilization.

The architecture is built as a pipeline:
1. **Input Layer**: Interacted with via the terminal CLI, a coding REPL, standard API endpoints, or a microphone wake listener.
2. **Cognitive Router**: Analyzes queries and routes them to a specific cognitive tier: **Reflex**, **Habit**, **Planner**, or **Reasoner**.
3. **Execution Guards**: Compares actions and paths against `SecurityEngine` rules.
4. **Action Dispatcher**: Routes verified payloads to components (Playwright DOM Controller, Electron Browser Portal, File Manager, PDF Skill, etc.).
5. **Unified Memory**: Updates ChromaDB long-term memory (with JSON-backed `MemoryEngine` fallback) and procedural logs.

---

## 2. Directory Map & Components

```
tess_cli/
├── cli.py                   # Terminal bootstrap, setup wizard, and CLI modes
├── api/
│   └── server.py            # FastAPI server and dual-device session manager
├── interfaces/
│   └── telegram_bot.py      # Telegram bridging logic
├── skills/
│   ├── base_skill.py        # Abstract base class for extensible plugins
│   ├── pdf_skill.py         # Fitz (PyMuPDF) based PDF creation & manipulation
│   └── code_review_skill.py # Static code analysis & feedback
└── core/
    ├── brain.py             # Client factory, rate-limit backoff, and JSON parsing
    ├── agent_loop.py        # Multi-step planning, reflection, and agent execution loop
    ├── orchestrator.py      # ActionDispatcher routing tasks dynamically
    ├── security.py          # SecurityEngine regex blacklist and path guardrails
    ├── coding_agent.py      # Interactive coding mode agent
    ├── coding_tools.py      # Filesystem utilities, surgical edits, and shell command tools
    ├── coding_engine.py     # Workspace scaffolding, debugging, and project test suite
    ├── dom_controller.py    # Playwright page actions and selector matching
    ├── whatsapp_client.py   # WhatsApp Web automation using browser sessions
    ├── knowledge_base.py    # ChromaDB persistent store with JSON fallback
    ├── memory_engine.py     # Fallback keyword-overlap JSON memory database
    └── cognitive_layers.py  # MemoryCentricCore, ProceduralLearner, and CognitiveRouter
```

---

## 3. Cognitive Routing Pipeline

TESS routes incoming user requests through four distinct levels of cognitive processing inside `CognitiveRouter`:

```mermaid
graph TD
    UserQuery[User Query] --> Router{Cognitive Router}
    Router -->|1. Simple command| Reflex[Reflex Layer: ReflexBrain]
    Router -->|2. Compiled graph| Habit[Habit Layer: ProceduralLearner]
    Router -->|3. Multi-step plan| Planner[Planner Layer: PlannerBrain]
    Router -->|4. Unseen/Conversational| Reasoner[Reasoner Layer: TaskBrain]
```

### 3.1 Reflex Layer (`ReflexBrain`)
* **Purpose**: Avoids LLM calls for deterministic actions (e.g. "screenshot", "mute", "volume up", "open notepad").
* **Mechanism**: Uses regular expressions and simple dictionaries to match queries and instantly return structured action JSONs.

### 3.2 Habit Layer (`ProceduralLearner`)
* **Purpose**: Executes repeated multi-step workflows previously learned by the system.
* **Mechanism**: Searches `MemoryCentricCore` for trigger-phrases mapped to compiled workflow graphs.

### 3.3 Planner Layer (`PlannerBrain`)
* **Purpose**: Handles complex, multi-step requests (e.g. "build a website", "refactor tests").
* **Mechanism**: Creates detailed milestone/task lists and executes step-by-step loops.

### 3.4 Reasoner Layer (`TaskBrain`)
* **Purpose**: Resolves conversational dialogue and novel requests.
* **Mechanism**: Generates responses using the main LLM client.

---

## 4. Unified Memory Subsystem

TESS combines three distinct memory strategies to prevent context drift and memory fragmentation:

```mermaid
graph LR
    subgraph Long-Term Memory
        KB[KnowledgeBase Wrapper] -->|ChromaDB Available| VectorDB[(ChromaDB Vector Store)]
        KB -->|ChromaDB Missing| FallbackJSON[(MemoryEngine JSON)]
    end
    subgraph Task & Habit Memory
        MCC[MemoryCentricCore] --> MCJSON[(memory_centric_default.json)]
    end
```

1. **Semantic RAG (`KnowledgeBase`)**:
   * Stores chat history, code indexes, and preferences.
   * Leverages ChromaDB for vector embeddings, gracefully falling back to a TF-IDF-based Jaccard similarity JSON database (`MemoryEngine`) if ChromaDB fails to load.
2. **Procedural & Fact Storage (`MemoryCentricCore`)**:
   * Tracks structured variables (e.g. styling choices) and compiles successful episodic actions into executable workflows.
3. **Session Context Distillation (`MemoryBrain`)**:
   * Evaluates historical message logs. When context reaches 80 messages, it generates a summary, stores it in `KnowledgeBase` for semantic retrieval, and prunes active memory.

---

## 5. Security & Boundary Architecture

To secure operations in **Autonomous Mode**, TESS implements safety checks directly at the low-level execution boundaries, rather than relying solely on upstream loops:

```mermaid
graph TD
    CMD[Command Execution Request] --> SecurityCheck{SecurityEngine.validate_action}
    SecurityCheck -->|Match Dangerous Regex / Sensitive Path| Block[Blocked & Logged]
    SecurityCheck -->|Permitted| Subprocess[subprocess.run / PowerShell]
```

### 5.1 Checked Security Boundaries
* **`Executor.execute_command`**: Blocks system control commands, recursive deletes, and shutdowns.
* **`CodingTools.run_command`**: Guards shell commands run by the developer agent.
* **`CodingEngine.test_project`**: Sanitizes custom test execution strings.
* **`CodingTools.write_file` & `edit_file`**: Enforces strict absolute workspace directory boundaries (`os.path.commonpath`) and prevents tampering with Windows system files or user configurations.

---

## 6. Subsystem Integrations

### 6.1 Playwright & Electron Portal Browser (`DOMController`)
* Integrates Playwright to control external Chrome/Edge instances.
* Features a local bridge (`http://localhost:8000`) connecting to the TESS Electron Browser Portal for seamless session sharing and custom browser UI rendering.

### 6.2 WhatsApp Agent (`WhatsAppClient`)
* Launches a persistent WhatsApp Web monitor.
* Can read incoming notifications, switch focus to specific contacts, and run auto-reply completions using custom personas.
