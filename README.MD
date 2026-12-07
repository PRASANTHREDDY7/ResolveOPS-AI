# 🛠️ ResolveOps AI: Autonomous IT Incident Resolution Agent

An AI agent that **investigates IT incidents, finds the root cause, asks a human for approval, fixes the problem and verifies the fix**, inside a sandboxed "fake company" built with Docker.

It is not a chatbot: it uses tools to check real services, reads their health and config, and takes (approved) actions.

![Demo](demo.gif)

---

## 💡 Why this project

I worked in IT support (printers, networks, classroom technology). When a user says *"the website is down"*, an engineer checks status → reads logs → finds the real cause → fixes → verifies.

The hard part is that **the symptom often points to the wrong place**:

- "The website shows an error", but the website is fine and the **database** behind it stopped.
- "The website is slow", every container is **running**, and the real cause is a **wrong port in the app config**.

ResolveOps AI automates this investigation, with a human approving every fix.

---

## ⚙️ How it works

```mermaid
flowchart TD
    A[User complaint] --> B[think: AI chooses a tool]
    B -->|tool call| C[use_tools: run check]
    C --> B
    B -->|answer ready| D[write_report + guardrails]
    D -->|nothing broken| E[END]
    D -->|problem found| F[⏸️ ask_approval: human y/n]
    F -->|rejected| E
    F -->|approved| G[fix: restart or restore config]
    G --> H[verify: plain Python checks]
    H --> E
```

Built with **LangGraph**: each step is a node, and the graph **pauses** (`interrupt`) for human approval and **resumes** from a checkpoint.

### The sandbox: a fake company

```
Browser ──► Nginx (web) ──► FastAPI (app) ──► PostgreSQL (db)
                                     └──────► Redis (cache)
```

`chaos.py` breaks this company on purpose, so the agent has real problems to solve.

| Incident | What breaks | What the user sees | Correct fix |
|---|---|---|---|
| `web_down` | Nginx stopped | Website unreachable | restart web |
| `app_down` | App crashed | 502 Bad Gateway | restart app |
| `db_down` | Database stopped | 500 error | restart db |
| `cache_down` | Redis stopped | Website very slow | restart redis |
| `config_error` | App uses the wrong Redis port (all containers running!) | Website very slow | restore config |

---

## 🧰 Tools

The AI can only **look**. Fix tools are run by the graph, and only after human approval.

| Tool | Type | Purpose |
|---|---|---|
| `check_service_status` | 👀 look | Is a container running? |
| `get_service_logs` | 👀 look | Last log lines |
| `check_website` | 👀 look | HTTP status + response time, like a user |
| `check_health` | 👀 look | App's report: is db / cache reachable? |
| `check_app_config` | 👀 look | Compare app settings with known good settings |
| `restart_service` | 🔧 fix | Restart a service (allowlist only) |
| `restore_config` | 🔧 fix | Restore known good app settings |

### 🛡️ Safety design

- **No terminal access** for the AI: only predefined tools.
- **Human-in-the-loop:** every fix needs approval.
- **Allowlist:** `restart_service` can only touch the 4 company services.
- **Verification in plain Python:** the agent does not decide whether the fix worked; code checks the website and health report.
- **Guardrails:** if every check is green, the report is forced to "nothing broken" (no fake problems).
- **Loop limit:** the graph stops after a fixed number of steps.

---

## 📊 Evaluation

`run_eval.py` runs every case automatically: **break → agent → auto-approve → verify → grade → reset**.
A case passes only if the agent names the **right service** *and* the **right fix**.

| Version | Change | Cases | Diagnosis accuracy | Resolution rate |
|---|---|---|---|---|
| v0 | Simple incidents only | 10 | 100% (tests too easy) | 100% |
| v1 | + config error cases, config tool, stricter checklist | 12 | **83%** | 90% |
| v2 | + deterministic guardrails after error analysis | 12 | **100%** | **100%** |

Average time per incident: **~20 s** with a local `qwen3:8b` model (Ollama).

**What I learned from the failures**

- With the first prompt, the agent **stopped at the symptom** ("the website is slow") instead of finding the cause → added a step-by-step checklist.
- On `config_error`, the agent **trusted the health report** and restarted Redis. Verification caught that nothing was fixed → added "confirm status before blaming" and `check_app_config`.
- v1 had 2 report inconsistencies (a broken service with fix "none", and a healthy system blamed on "web") → fixed with plain-code guardrails.

**Limitations:** 12 cases, 5 incident types, one model. Next steps: more incident types (disk full, two failures at once, unknown → escalate), more phrasings per incident, and comparing models.

---

## 🧱 Tech stack

Python · LangGraph · LangChain · Ollama (`qwen3:8b`) · Pydantic · Streamlit · Docker Compose · Nginx · FastAPI · PostgreSQL · Redis

---

## 🚀 Run it

Requirements: Docker Desktop, Ollama with `qwen3:8b`, Python 3.12, `uv`.

```bash
# 1. Start the fake company
docker compose up -d

# 2. Set up Python
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -r requirements.txt

# 3. Dashboard
streamlit run app.py

# Or from the terminal
python chaos.py break db_down
python graph_agent.py "Users get an error when they open the website."

# Run the evaluation
python run_eval.py
```

---

## 📁 Project structure

```
├── app/               # Fake company app (FastAPI): db + cache + /health
├── nginx/             # Nginx config (forwards requests to the app)
├── docker-compose.yml # The 4 services
├── chaos.py           # Breaks / resets the company
├── tools.py           # The agent's tools (look + fix)
├── graph_agent.py     # The LangGraph agent
├── app.py             # Streamlit dashboard
├── run_eval.py        # Automatic evaluation
├── eval_cases.json    # Test cases with expected answers
└── eval_results.json  # Latest results
```