# =====================================================
# ResolveOps AI - Streamlit dashboard
# =====================================================
import json
import subprocess
import sys
import uuid

import streamlit as st
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.types import Command

from graph_agent import agent, SYSTEM_PROMPT
from tools import check_service_status, check_website

st.set_page_config(page_title="ResolveOps AI", page_icon="🛠️", layout="wide")

SERVICES = ["web", "app", "db", "redis"]
INCIDENTS = ["web_down", "app_down", "db_down", "cache_down", "config_error"]


# ---------- 1. Memory between clicks ----------
if "log" not in st.session_state:
    st.session_state.log = []
    st.session_state.stage = "idle"
    st.session_state.thread_id = None
    st.session_state.question = ""


def add(line):
    st.session_state.log.append(line)
    st.markdown(line)


# ---------- 2. Show what each box of the graph did ----------
def show(node, data):
    if node == "think":
        for call in data["messages"][-1].tool_calls:
            add(f"🤖 AI calls **{call['name']}** `{call['args']}`")
    elif node == "use_tools":
        for message in data["messages"]:
            add(f"&nbsp;&nbsp;&nbsp;&nbsp;↳ `{message.content[:200]}`")
    elif node == "write_report":
        report = data["report"]
        add(f"📋 **Root cause:** `{report['root_cause_service']}`: {report['root_cause']}")
        add(f"🛠️ **Proposed fix:** `{report['fix_action']}`")
    elif node == "fix":
        add(f"🔧 {data['fix_result']}")
    elif node == "verify":
        add(f"🏁 **Final status: {data['status']}**")


# ---------- 3. Run the graph (until it ends or asks for approval) ----------
def run(graph_input):
    config = {"configurable": {"thread_id": st.session_state.thread_id}, "recursion_limit": 20}
    for update in agent.stream(graph_input, config, stream_mode="updates"):
        for node, data in update.items():
            if node == "__interrupt__":
                st.session_state.question = data[0].value
                st.session_state.stage = "waiting"
                return
            show(node, data)

    final = agent.get_state(config).values
    if final["report"]["root_cause_service"] == "none":
        add("✅ **Nothing is broken. No fix needed.**")
    elif not final.get("approved"):
        add("⏹️ **Fix rejected. Nothing was changed.**")
    st.session_state.stage = "done"


def chaos(*args):
    subprocess.run([sys.executable, "chaos.py", *args], capture_output=True)


# ---------- 4. Sidebar: company status + break buttons ----------
with st.sidebar:
    st.header("🏢 Company status")
    for service in SERVICES:
        status = check_service_status(service)
        icon = "🟢" if status == "running" else "🔴"
        st.write(f"{icon} **{service}**: {status}")
    st.write(f"🌐 Website: {check_website()}")
    st.button("🔄 Refresh")

    st.divider()
    st.header("💥 Break something")
    incident = st.selectbox("Incident", INCIDENTS)
    if st.button("Break"):
        chaos("break", incident)
        st.rerun()
    if st.button("Reset everything"):
        chaos("reset")
        st.rerun()


# ---------- 5. Main page ----------
st.title("🛠️ ResolveOps AI")
st.caption("An AI agent that investigates IT incidents, asks for approval, fixes and verifies.")

incident_tab, eval_tab = st.tabs(["🚨 Incident", "📊 Evaluation"])

with incident_tab:
    complaint = st.text_input("What is the problem?", "The website is very slow today.")

    if st.button("🔍 Investigate", type="primary"):
        st.session_state.log = []
        st.session_state.thread_id = str(uuid.uuid4())
        add(f"👤 **User:** {complaint}")
        with st.spinner("AI is investigating..."):
            run({"messages": [SystemMessage(SYSTEM_PROMPT), HumanMessage(complaint)]})
        st.rerun()

    for line in st.session_state.log:
        st.markdown(line)

    if st.session_state.stage == "waiting":
        st.warning(st.session_state.question)
        approve_col, reject_col = st.columns(2)
        if approve_col.button("✅ Approve", width="stretch"):
            add("👤 **You approved the fix.**")
            with st.spinner("Fixing and verifying..."):
                run(Command(resume="y"))
            st.rerun()
        if reject_col.button("❌ Reject", width="stretch"):
            add("👤 **You rejected the fix.**")
            run(Command(resume="n"))
            st.rerun()

with eval_tab:
    try:
        rows = json.load(open("eval_results.json"))
        correct = sum(row["correct"] for row in rows)
        broken = [row for row in rows if row["expected"] != "none"]
        resolved = sum("RESOLVED" in row["status"] for row in broken)
        col1, col2, col3 = st.columns(3)
        col1.metric("Diagnosis accuracy", f"{round(100 * correct / len(rows))}%")
        col2.metric("Resolution rate", f"{round(100 * resolved / len(broken))}%")
        col3.metric("Avg time per incident", f"{round(sum(r['seconds'] for r in rows) / len(rows), 1)}s")
        st.dataframe(rows, width="stretch")
    except FileNotFoundError:
        st.info("Run `python run_eval.py` first.")