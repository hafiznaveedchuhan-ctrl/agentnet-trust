"""The same team task, but every agent is its own process talking over HTTP.

    python multiprocess_demo.py            # starts the network + 3 agents, posts a job, prints the report
Open http://localhost:8020 while it runs to watch the control panel.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx

from agentnet.school_data import messy_grade_sheet

PORT = int(os.environ.get("AGENTNET_PORT", "8020"))
URL = f"http://localhost:{PORT}"


def main():
    env = {**os.environ, "AGENTNET_EMPTY": "1"}
    procs = [subprocess.Popen([sys.executable, "-m", "uvicorn", "agentnet.server:app",
                               "--port", str(PORT), "--log-level", "warning"], env=env)]
    try:
        for _ in range(50):
            try:
                httpx.get(URL + "/api/state"); break
            except httpx.HTTPError:
                time.sleep(0.2)
        for role, owner in (("cleaner", "Riverside Academy"), ("analyst", "Northfield Tutors"),
                            ("reporter", "Hilltop School")):
            procs.append(subprocess.Popen([sys.executable, "-m", "agentnet.remote", "--role", role,
                                           "--owner", owner, "--server", URL]))
        time.sleep(3)
        job = httpx.post(URL + "/api/jobs", json={
            "by": "Ms. Khan (teacher)", "capability": "write_report",
            "spec": {"rows": messy_grade_sheet(seed=7)},
            "reason": "I need to know which students need help before parent meetings"}).json()
        print(f"Ms. Khan posted job {job['task_id']} over HTTP")
        for _ in range(120):
            t = next(x for x in httpx.get(URL + "/api/tasks").json() if x["task_id"] == job["task_id"])
            if t["status"] in ("verified", "failed"):
                break
            time.sleep(0.5)
        print(f"\nJob {t['task_id']}: {t['status'].upper()} ({t['check_report']})\n")
        if t["result"]:
            print(t["result"]["text"])
        ok = httpx.get(URL + "/api/state").json()["log_ok"]
        print(f"\nAudit chain intact: {ok}")
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
