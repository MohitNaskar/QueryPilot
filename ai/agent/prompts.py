"""Prompt builders. The model is an untrusted author: nothing here is a security boundary, the
validator is."""

from __future__ import annotations

from ai.agent.state import SqlAttempt

SYSTEM_PROMPT_TEMPLATE = """You are a PostgreSQL SQL expert for a retail company's analytics database.
Your ONLY job is to write a single SELECT statement that answers the user's question.

HARD RULES (the query will be rejected if you break any of these):
- Write exactly one SELECT statement.
- No INSERT, UPDATE, DELETE, DROP, CREATE, ALTER, TRUNCATE, COPY.
- No SET, RESET, SHOW, EXECUTE, EXPLAIN.
- No writable CTEs (WITH … INSERT/UPDATE/DELETE).
- No SELECT INTO.
- No FOR UPDATE or FOR SHARE.
- Only use the tables and columns listed in the schema below.
- No pg_catalog, information_schema, or any system schema.
- No functions: pg_sleep, pg_read_file, lo_import, or similar.
- Do not add a LIMIT clause.

Respond with ONLY the SQL query inside a ```sql code block.
No explanation, no commentary, no alternatives.

{schema_context}"""


def build_system_prompt(schema_context: str) -> str:
    # str.format is applied to the template only; braces inside schema_context are left alone.
    return SYSTEM_PROMPT_TEMPLATE.format(schema_context=schema_context)


def build_first_attempt_message(question: str) -> str:
    return f"Question: {question}"


def build_retry_message(question: str, attempt: SqlAttempt, attempt_number: int) -> str:
    errors = attempt["validation_errors"]
    error = errors[0] if errors else (attempt["execution_error"] or "The query could not be used.")
    return (
        f"Question: {question}\n\n"
        f"Attempt {attempt_number} failed.\n\n"
        f"SQL you wrote:\n```sql\n{attempt['sql']}\n```\n\n"
        f"Error: {error}"
    )


def build_finding_prompt(question: str, n_rows: int, column_keys: list[str], sample_json: str) -> str:
    """The one extra model call: a one-sentence summary of the result."""
    sample = f"First rows (up to 5): {sample_json}\n\n" if sample_json else ""
    return (
        f"The user asked: '{question}'\n\n"
        f"The query returned {n_rows} rows with columns: {column_keys}.\n"
        f"{sample}"
        "Write exactly one sentence summarising the key finding. "
        "Be specific: include numbers, names or dates from the data. "
        "Do not start with 'The query' or 'The data'."
    )
