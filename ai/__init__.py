"""QueryPilot's AI code: the Gemini model cascade, the schema description and the LangGraph agent.

Rules for this package:
- It never imports from backend/ (checked by backend/tests/agent/test_isolation.py). Everything it needs
  (the SQL validator, the database engine, the schema metadata, the policy values, the API key) is passed
  in as an argument. backend/app/services/query_service.py is the one place that wires them together.
- It never opens a database connection of its own and never holds a password.
- It trusts nothing the model writes: generated SQL only runs after the injected validator approves it.
"""
