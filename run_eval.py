import json
import subprocess
import sys
import time

from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.types import Command

from graph_agent import agent, SYSTEM_PROMPT
from tools import check_website, check_health


def chaos(*args):
    subprocess.run([sys.executable, "chaos.py", *args], capture_output=True)


def wait_until_healthy():
    for attempt in range(15):
        if '"status":"ok"' in check_health():
            check_website()
            return
        time.sleep(2)


def run_agent(case):
    config = {"configurable": {"thread_id": case["id"]}, "recursion_limit": 20}
    start = {"messages": [SystemMessage(SYSTEM_PROMPT), HumanMessage(case["complaint"])]}
    result = agent.invoke(start, config)
    if "__interrupt__" in result:
        result = agent.invoke(Command(resume="y"), config)
    return result


cases = json.load(open("eval_cases.json"))
rows = []

for case in cases:
    print(f"\n===== {case['id']}: {case['complaint']}")

    if case["incident"] != "none":
        chaos("break", case["incident"])

    start_time = time.time()
    result = run_agent(case)
    seconds = round(time.time() - start_time, 1)

    found = result["report"]["root_cause_service"]
    fix_found = result["report"]["fix_action"]
    correct = found == case["expected"] and fix_found == case["expected_fix"]
    status = result.get("status", "-")
    rows.append({"id": case["id"], "expected": case["expected"], "found": found,
                 "fix": fix_found, "correct": correct, "status": status, "seconds": seconds})

    chaos("reset")
    wait_until_healthy()

print("\n\n📊 RESULTS")
print(f"{'ID':9} {'EXPECTED':9} {'FOUND':7} {'FIX':15} {'OK':4} {'TIME':6} STATUS")
for row in rows:
    mark = "✅" if row["correct"] else "❌"
    print(f"{row['id']:9} {row['expected']:9} {row['found']:7} {row['fix']:15} {mark:4} {row['seconds']:<6} {row['status']}")

total = len(rows)
correct_count = sum(row["correct"] for row in rows)
resolved = sum("RESOLVED ✅" in row["status"] for row in rows)
broken = sum(case["incident"] != "none" for case in cases)
average_time = round(sum(row["seconds"] for row in rows) / total, 1)
print(f"\nDiagnosis accuracy (service + fix): {correct_count}/{total} = {round(100 * correct_count / total)}%")
print(f"Resolution rate: {resolved}/{broken} = {round(100 * resolved / broken)}%")
print(f"Average time per incident: {average_time}s")
with open("eval_results.json", "w") as file:
    json.dump(rows, file, indent=2)
print("Saved: eval_results.json")