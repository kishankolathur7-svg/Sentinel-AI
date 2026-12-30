# services

**Owner:** P1

**What goes here:** Connects the API to the work of the other parts, and runs it in the background.

- `ai.py` chooses the AI once, from the settings.
- `document_reader.py` reads uploaded files with P2's code, lets P4's code check the text before the
  AI gets it, and saves the pieces.
- `file_answers.py` answers a task with P2's code. It is an `AgentRunner`.
- `task_runner.py` runs tasks inside the API, lets P4's code check each answer, and saves the status.

**Notes:** P5 can replace `FileAnswers` with an own `AgentRunner` in `backend/app/main.py`, and later
`TaskRunner` with a separate worker.
