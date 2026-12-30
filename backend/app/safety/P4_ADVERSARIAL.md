# Adversarial regression suite

Run `python -m pytest tests/unit/test_p4_adversarial.py -q` for the regression suite.
The setup script also writes a local JUnit XML report in the system temporary directory.

Tests cover known injection patterns, benign controls, context budgets, privacy,
registered tool policy, task ownership, nested output, evidence and provider errors.
These are synthetic fixtures, not a measured attack-detection rate or live penetration test.
Task ownership checks do not establish document-level authorization. Provider tests are mocked.
Runtime integration, semantic grounding, arbitrary obfuscation and live testing remain pending.
