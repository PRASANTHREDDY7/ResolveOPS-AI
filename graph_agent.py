
# ---------- 1. Imports ----------
import sys
import time
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel
from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.types import interrupt, Command
from langgraph.checkpoint.memory import InMemorySaver

from tools import (
    check_service_status,
    get_service_logs,
    check_website,
    check_health,
    check_app_config,
    restart_service,
    restore_config,
)


# ---------- 2. Tools the AI can use (look only) ----------
TOOLS = {
    "check_service_status": check_service_status,
    "get_service_logs": get_service_logs,
    "check_website": check_website,
    "check_health": check_health,
    "check_app_config": check_app_config,
}


# ---------- 3. Rules for the AI ----------
SYSTEM_PROMPT = """You are an IT support engineer for a small company.
The company has 4 services: web (nginx) -> app (FastAPI) -> db (postgres) and redis (cache).

Investigate step by step:
1. Check the website.
2. Check the app health report.
3. If something looks down, confirm it with check_service_status for that service.
4. If the health report says a service is down but check_service_status says it is running,
   you MUST call check_app_config. The app may be using a wrong setting to reach it.
5. Read the logs of the service you suspect.

Rules:
- Never stop at the symptom. "The website is slow" is a symptom, not a root cause.
- Never blame a service before you check its status.
- The root cause must name ONE service (web, app, db or redis) and what is wrong with it.
- If every check is fine, say so. Do not guess.
- Only give tools the inputs they accept.

When you are done, answer in this format:
Root cause: ...
Evidence: ...
Suggested fix: ..."""


# ---------- 4. The AI ----------
llm = ChatOllama(model="qwen3:8b", reasoning=False, temperature=0)
llm_with_tools = llm.bind_tools(list(TOOLS.values()))


# ---------- 5. Report form ----------
class IncidentReport(BaseModel):
    root_cause_service: Literal["web", "app", "db", "redis", "none"]
    root_cause: str
    evidence: list[str]
    fix_action: Literal["restart", "restore_config", "none"]


reporter = llm.with_structured_output(IncidentReport)

REPORT_PROMPT = """Turn this incident investigation into a report.
For fix_action choose:
- "restart" if a service is stopped or down
- "restore_config" if a setting in the app config is wrong
- "none" if nothing is broken

Investigation:
"""


# ---------- 6. State (the shared notebook) ----------
class State(TypedDict):
    messages: Annotated[list, add_messages]
    report: dict
    approved: bool
    fix_result: str
    status: str


# ---------- 7. Boxes (nodes) ----------
def think(state: State):
    answer = llm_with_tools.invoke(state["messages"])
    return {"messages": [answer]}


def use_tools(state: State):
    last = state["messages"][-1]
    results = []
    for call in last.tool_calls:
        tool = TOOLS.get(call["name"])
        try:
            result = tool(**call["args"])
        except Exception as error:
            result = f"Tool error: {error}"
        print(f"🔧 {call['name']} {call['args']} → {result[:150]}")
        results.append(ToolMessage(content=result, tool_call_id=call["id"]))
    return {"messages": results}
def everything_is_healthy():
    if not check_website().startswith("HTTP 200"):
        return False
    if '"status":"ok"' not in check_health():
        return False
    for service in ["web", "app", "db", "redis"]:
        if check_service_status(service) != "running":
            return False
    return True
def write_report(state: State):
    investigation = state["messages"][-1].content
    report = reporter.invoke(REPORT_PROMPT + investigation).model_dump()

    # Guardrail 1: if every check is green, nothing is broken
    if everything_is_healthy():
        report["root_cause_service"] = "none"
        report["fix_action"] = "none"

    # Guardrail 2: a broken service always needs a fix
    elif report["root_cause_service"] != "none" and report["fix_action"] == "none":
        report["fix_action"] = "restart"

    print("\n📋 Report:", report)
    return {"report": report}

def ask_approval(state: State):
    service = state["report"]["root_cause_service"]
    action = state["report"]["fix_action"]
    if action == "restore_config":
        question = "🙋 Restore the app config to the known good settings? (y/n)"
    else:
        question = f"🙋 Restart '{service}' to fix it? (y/n)"
    answer = interrupt(question)
    return {"approved": answer.strip().lower() == "y"}


def fix(state: State):
    service = state["report"]["root_cause_service"]
    action = state["report"]["fix_action"]
    if action == "restore_config":
        result = restore_config()
    else:
        result = restart_service(service)
    print("🔧 Fix:", result)
    return {"fix_result": result}


def verify(state: State):
    for attempt in range(5):
        time.sleep(2)
        website = check_website()
        health = check_health()
        print(f"🔍 Verify {attempt + 1}: website → {website} | health → {health}")
        if website.startswith("HTTP 200") and '"status":"ok"' in health:
            return {"status": "RESOLVED ✅"}
    return {"status": "NOT RESOLVED ❌ - escalate to a human engineer"}


# ---------- 8. Decisions ----------
def after_think(state: State):
    if state["messages"][-1].tool_calls:
        return "use_tools"
    return "write_report"


def after_report(state: State):
    if state["report"]["root_cause_service"] == "none" or state["report"]["fix_action"] == "none":
        return END
    return "ask_approval"


def after_approval(state: State):
    if state["approved"]:
        return "fix"
    return END


# ---------- 9. Flowchart ----------
graph = StateGraph(State)
graph.add_node("think", think)
graph.add_node("use_tools", use_tools)
graph.add_node("write_report", write_report)
graph.add_node("ask_approval", ask_approval)
graph.add_node("fix", fix)
graph.add_node("verify", verify)

graph.add_edge(START, "think")
graph.add_conditional_edges("think", after_think)
graph.add_edge("use_tools", "think")
graph.add_conditional_edges("write_report", after_report)
graph.add_conditional_edges("ask_approval", after_approval)
graph.add_edge("fix", "verify")
graph.add_edge("verify", END)

agent = graph.compile(checkpointer=InMemorySaver())


# ---------- 10. Run ----------
if __name__ == "__main__":
    complaint = sys.argv[1]
    config = {"configurable": {"thread_id": "incident-1"}, "recursion_limit": 20}
    start = {"messages": [SystemMessage(SYSTEM_PROMPT), HumanMessage(complaint)]}

    result = agent.invoke(start, config)

    if "__interrupt__" in result:
        question = result["__interrupt__"][0].value
        answer = input("\n" + question + " ")
        result = agent.invoke(Command(resume=answer), config)

    if result["report"]["root_cause_service"] == "none":
        print("\n✅ Nothing is broken. No fix needed.")
    elif not result.get("approved"):
        print("\n⏹️ Fix not approved. Nothing was changed.")
    else:
        print("\nFinal status:", result["status"])