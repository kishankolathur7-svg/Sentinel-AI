# agents

**Owner:** P5

**What goes here:** The agent graph: plan, check policy, run tools, check output.

**Expected interface:** `AgentRunner` in `backend/app/core/interfaces.py`

**Notes:** Call `PolicyEngine.check()` before every tool. Return a plain dictionary that can become JSON.
