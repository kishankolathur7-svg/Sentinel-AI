# llm

**Owner:** P2

**What goes here:** LLM gateway: the only place that calls a language model.

**Expected interface:** `LLMGateway` in `backend/app/core/interfaces.py`

**Notes:** Return an `LLMResponse`. Set `is_mock=False` only when a real model answered.
