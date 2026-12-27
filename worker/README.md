# worker

**Owner:** P5

**What goes here:** PLACEHOLDER: the background process that runs queued tasks.

**Expected interface:** `AgentRunner` in `backend/app/core/interfaces.py`

**Notes:** Nothing runs here yet, so tasks stay QUEUED. The worker will pick up a QUEUED task, mark it RUNNING, call `AgentRunner.run()` and save the result.
