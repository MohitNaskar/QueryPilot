"""Graph assembly: create_agent() wires the nodes together and returns a compiled LangGraph.

    START -> build_context -> generate -> validate -+-> execute -+-> format -> END
                                 ^                  |            |
                                 +------ retry -----+------------+      (terminal nodes: awaiting_approval,
                                                                          blocked, failed -> END)

Every dependency is passed in. This module imports nothing from backend/.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from ai.agent.nodes import (
    awaiting_approval_node,
    blocked_node,
    classify_failure,
    failed_node,
    make_build_schema_context_node,
    make_execute_sql_node,
    make_format_result_node,
    make_generate_sql_node,
    make_validate_sql_node,
    reviewer_bypass_node,
)
from ai.agent.state import AgentState
from ai.schema.context import SchemaInfo


def after_generate(state: AgentState) -> str:
    """The model could not be reached at all: stop here, there is nothing to validate."""
    return "end" if state["status"] == "failed" else "validate"


def after_validate(state: AgentState) -> str:
    # Resuming after a reviewer approved this query: it was validated before it was parked.
    if state.get("skip_to_execution") and state.get("approval_granted"):
        # Even on approved-resume, honour a cancellation that arrived while we were waiting.
        if state.get("cancel_check") and state["cancel_check"]():
            return "end"
        return "execute"
    result = state["validation_result"] or {}
    if result.get("valid") and result.get("needs_approval") and not state.get("approval_granted"):
        # Reviewers' own queries bypass the approval gate, but the bypass is recorded explicitly.
        if state.get("user_role") == "reviewer":
            return "reviewer_bypass"
        return "awaiting_approval"
    if result.get("valid"):
        # Check for cancellation right before the SQL runs: this is the last safe exit point.
        if state.get("cancel_check") and state["cancel_check"]():
            return "end"
        return "execute"
    # retry_count is the number of attempts made, so this allows max_retries retries after the first try.
    if state["retry_count"] <= state["max_retries"]:
        return "retry"
    # No retries left. blocked = a policy rule said no; failed = the SQL was not usable text.
    return classify_failure(result.get("errors", []))


def after_reviewer_bypass(state: AgentState) -> str:
    """Cancel check after bypass node — the last safe exit before the SQL runs."""
    if state.get("cancel_check") and state["cancel_check"]():
        return "end"
    return "execute"


def after_execute(state: AgentState) -> str:
    if state["status"] == "timed_out":
        return "end"
    last = state["attempts"][-1]
    if last["execution_error"] is None:
        return "format"
    # An approved query cannot be regenerated (generate and validate are skipped on resume), so a retry
    # would run the same SQL again until LangGraph's recursion limit. A new SQL would need new approval.
    if state.get("skip_to_execution"):
        return "failed"
    if state["retry_count"] <= state["max_retries"]:
        return "retry"
    return "failed"


def create_agent(
    *,
    llm: Any,
    validator: Callable[[str], Any],
    engine: Any,
    schema: SchemaInfo,
    max_rows: int | None = None,
    statement_timeout: str = "10s",
    finding_sample_rows: int = 5,
):
    """Build the agent.

    llm        the model (anything with .invoke(messages) -> a message with .content)
    validator  validate(sql) -> ValidationResult; the only gate before execution
    engine     a SQLAlchemy engine for the read-only role
    schema     the metadata and policy values the schema description is built from
    finding_sample_rows  how many result rows are sent to the model to write the one-sentence finding
                         (0 sends none)
    """
    graph = StateGraph(AgentState)
    graph.add_node("build_context", make_build_schema_context_node(schema))
    graph.add_node("generate", make_generate_sql_node(llm))
    graph.add_node("validate", make_validate_sql_node(validator))
    graph.add_node("execute", make_execute_sql_node(engine, max_rows=max_rows or schema.max_rows, statement_timeout=statement_timeout))
    graph.add_node("format", make_format_result_node(llm, finding_sample_rows=finding_sample_rows))
    graph.add_node("awaiting_approval", awaiting_approval_node)
    graph.add_node("reviewer_bypass", reviewer_bypass_node)
    graph.add_node("blocked", blocked_node)
    graph.add_node("failed", failed_node)

    graph.add_edge(START, "build_context")
    graph.add_edge("build_context", "generate")
    graph.add_conditional_edges("generate", after_generate, {"validate": "validate", "end": END})
    graph.add_conditional_edges(
        "validate",
        after_validate,
        {
            "awaiting_approval": "awaiting_approval",
            "reviewer_bypass": "reviewer_bypass",
            "execute": "execute",
            "retry": "generate",
            "blocked": "blocked",
            "failed": "failed",
            "end": END,
        },
    )
    graph.add_conditional_edges(
        "reviewer_bypass",
        after_reviewer_bypass,
        {"execute": "execute", "end": END},
    )
    graph.add_conditional_edges(
        "execute",
        after_execute,
        {"end": END, "format": "format", "retry": "generate", "failed": "failed"},
    )
    for terminal in ("awaiting_approval", "blocked", "failed", "format"):
        graph.add_edge(terminal, END)

    # No checkpointer: nothing is persisted in this step.
    return graph.compile(checkpointer=None)
