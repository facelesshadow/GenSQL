"""LangGraph orchestration for a guarded Text2SQL workflow."""

from __future__ import annotations

import json
import operator
import re
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph

# LangGraph Studio imports this file directly from langgraph.json, rather than
# as a package module, so this must be an absolute package import.
from gensql.database import SQLValidationError, SQLiteReadOnlyDB, validate_sql

MAX_SCHEMA_ATTEMPTS = 3
MAX_QUERY_ATTEMPTS = 3


class Text2SQLState(TypedDict, total=False):
    question: str
    chat_history: list[BaseMessage]
    schema_messages: Annotated[list[BaseMessage], operator.add]
    query_messages: Annotated[list[BaseMessage], operator.add]
    schema: str
    schema_feedback: str
    schema_attempts: int
    sql: str
    query_feedback: str
    query_attempts: int
    final_answer: str
    execution_result: dict[str, Any]


def _content(message: BaseMessage) -> str:
    content = message.content
    return content if isinstance(content, str) else json.dumps(content)


def _json_object(text: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        value = json.loads(match.group())
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        return None


def _chat_context(state: Text2SQLState) -> str:
    """Give both agents user conversation context, not each other's tool logs."""
    history = state.get("chat_history", [])
    if not history:
        return "(No prior chat history.)"
    return "\n".join(f"{message.type}: {_content(message)}" for message in history)


def _looks_like_grounded_schema(schema: str) -> bool:
    """Reject an answer masquerading as a schema grounding before SQL generation."""
    has_table = bool(re.search(r"\btable\b|sqlite_master", schema, re.IGNORECASE))
    has_columns = bool(re.search(r"\bcolumns?\b|\bCREATE\s+TABLE\b", schema, re.IGNORECASE))
    return has_table and has_columns


def _run_tool_agent(model: ChatOllama, seed: list[BaseMessage], db_tool: Any) -> tuple[list[BaseMessage], str]:
    """Run a bounded tool-call loop and return only this agent's transcript."""
    transcript = list(seed)
    bound_model = model.bind_tools([db_tool])
    for _ in range(8):
        response = bound_model.invoke(transcript)
        transcript.append(response)
        if not response.tool_calls:
            return transcript[len(seed) :], _content(response)
        for call in response.tool_calls:
            if call["name"] != db_tool.name:
                tool_result = "Only the database tool is available."
            else:
                tool_result = db_tool.invoke(call["args"])
            transcript.append(ToolMessage(content=str(tool_result), tool_call_id=call["id"]))
    return transcript[len(seed) :], "Tool-call budget exhausted before an answer was produced."


def build_graph(
    database_path: str | Path,
    *,
    model_name: str = "gemma4:e4b",
    ollama_base_url: str | None = None,
    max_rows: int = 100,
):
    """Compile the Text2SQL LangGraph application."""
    db = SQLiteReadOnlyDB(database_path, max_rows=max_rows)
    model = ChatOllama(model=model_name, base_url=ollama_base_url, temperature=0)

    @tool("database_query")
    def database_query(sql: str) -> str:
        """Run one guarded read-only SQLite query. Never use SELECT *. Results are capped."""
        try:
            return json.dumps(db.execute(sql), default=str)
        except (SQLValidationError, sqlite_error()) as exc:
            return f"DATABASE_TOOL_ERROR: {exc}"

    def schema_grounder(state: Text2SQLState) -> dict[str, Any]:
        prior = state.get("schema_messages", [])
        catalog = db.schema_catalog()
        prompt = [
            SystemMessage(content=(
                "You are the schema grounding agent. Discover only the smallest relevant SQLite schema. "
                "Use database_query as needed. You must avoid SELECT *. Inspect sqlite_master and PRAGMA is prohibited, "
                "so obtain table DDL from sqlite_master and sample named columns. End with a concise schema grounding containing "
                "table names, exact columns, joins, and relevant value conventions. Do not answer the user question and do not "
                "write SQL for it. Your final response must explicitly label each table and its columns. The supplied catalog is "
                "authoritative: use the database tool only when it lacks a value convention or example needed to answer the question."
            )),
            HumanMessage(content=(
                f"Authoritative database catalog (do not invent names outside it):\n{catalog}\n\n"
                f"Chat history:\n{_chat_context(state)}\n\nCurrent user question: {state['question']}\n"
                f"Verifier feedback: {state.get('schema_feedback', 'None')}"
            ))
        ]
        additions, schema = _run_tool_agent(model, prompt + prior, database_query)
        # Keep the source-of-truth catalog even when a model returns an answer
        # rather than the requested schema summary. This preserves grounded SQL
        # generation while still allowing the agent to narrow the relevant part.
        grounded_schema = f"Authoritative database catalog:\n{catalog}\n\nAgent grounding:\n{schema}"
        return {"schema_messages": additions, "schema": grounded_schema, "schema_attempts": state.get("schema_attempts", 0) + 1}

    def schema_verifier(state: Text2SQLState) -> dict[str, Any]:
        if not _looks_like_grounded_schema(state.get("schema", "")):
            return {"schema_feedback": "The previous response was not a grounded schema. List the exact table names and explicit columns needed; do not answer the question."}
        prompt = (
            "Assess whether the grounded schema can answer the question. Return only JSON: "
            '{"sufficient": true|false, "reason": "..."}. Be conservative.\n'
            f"Chat history:\n{_chat_context(state)}\n\nQuestion: {state['question']}\nSchema grounding:\n{state.get('schema', '')}"
        )
        verdict = _json_object(_content(model.invoke([HumanMessage(content=prompt)]))) or {}
        if verdict.get("sufficient") is True:
            return {"schema_feedback": ""}
        return {"schema_feedback": str(verdict.get("reason", "Schema sufficiency verdict was not usable; identify exact tables and columns."))}

    def route_schema(state: Text2SQLState) -> Literal["query_generator", "schema_grounder", "insufficient"]:
        if not state.get("schema_feedback"):
            return "query_generator"
        if state.get("schema_attempts", 0) >= MAX_SCHEMA_ATTEMPTS:
            return "insufficient"
        return "schema_grounder"

    def insufficient(_: Text2SQLState) -> dict[str, Any]:
        return {"final_answer": "DB is insufficient"}

    def query_generator(state: Text2SQLState) -> dict[str, Any]:
        prior = state.get("query_messages", [])
        prompt = [
            SystemMessage(content=(
                "You are the SQL generation agent. Produce exactly one SQLite SELECT or read-only WITH query that answers the user. "
                "Never use SELECT *, always use explicit column names, and rely only on the provided grounded schema. "
                "You may use database_query to inspect data. In your final response put the SQL in a ```sql fenced block and nothing else."
            )),
            HumanMessage(content=(f"Chat history:\n{_chat_context(state)}\n\nQuestion: {state['question']}\nGrounded schema:\n{state.get('schema', '')}\n"
                                  f"Verifier feedback: {state.get('query_feedback', 'None')}")),
        ]
        additions, answer = _run_tool_agent(model, prompt + prior, database_query)
        fenced = re.search(r"```sql\s*(.*?)```", answer, re.IGNORECASE | re.DOTALL)
        sql = (fenced.group(1) if fenced else answer).strip()
        return {"query_messages": additions, "sql": sql, "query_attempts": state.get("query_attempts", 0) + 1}

    def query_verifier(state: Text2SQLState) -> dict[str, Any]:
        sql = state.get("sql", "")
        try:
            checked = validate_sql(sql, max_rows)
            db.explain(checked.sql)
        except Exception as exc:
            return {"query_feedback": f"SQL safety, syntax, or schema validation failed: {exc}"}
        prompt = (
            "Does this SQLite query answer the question using the grounded schema? Return only JSON: "
            '{"sufficient": true|false, "reason": "..."}.\n'
            f"Chat history:\n{_chat_context(state)}\n\nQuestion: {state['question']}\nSchema: {state.get('schema', '')}\nSQL: {checked.sql}"
        )
        verdict = _json_object(_content(model.invoke([HumanMessage(content=prompt)]))) or {}
        if verdict.get("sufficient") is True:
            return {"sql": checked.sql, "query_feedback": ""}
        return {"query_feedback": str(verdict.get("reason", "Query semantic verdict was not usable; emit a precise answer query."))}

    def route_query(state: Text2SQLState) -> Literal["executor", "query_generator", "query_failed"]:
        if not state.get("query_feedback"):
            return "executor"
        if state.get("query_attempts", 0) >= MAX_QUERY_ATTEMPTS:
            return "query_failed"
        return "query_generator"

    def query_failed(_: Text2SQLState) -> dict[str, Any]:
        return {"final_answer": "A valid SQL query could not be generated."}

    def executor(state: Text2SQLState) -> dict[str, Any]:
        result = db.execute(state["sql"])
        return {"execution_result": result, "final_answer": json.dumps(result, default=str)}

    graph = StateGraph(Text2SQLState)
    graph.add_node("schema_grounder", schema_grounder)
    graph.add_node("schema_verifier", schema_verifier)
    graph.add_node("insufficient", insufficient)
    graph.add_node("query_generator", query_generator)
    graph.add_node("query_verifier", query_verifier)
    graph.add_node("query_failed", query_failed)
    graph.add_node("executor", executor)
    graph.add_edge(START, "schema_grounder")
    graph.add_edge("schema_grounder", "schema_verifier")
    graph.add_conditional_edges("schema_verifier", route_schema)
    graph.add_edge("insufficient", END)
    graph.add_edge("query_generator", "query_verifier")
    graph.add_conditional_edges("query_verifier", route_query)
    graph.add_edge("query_failed", END)
    graph.add_edge("executor", END)
    return graph.compile()


# Studio imports this compiled graph through langgraph.json.  Use an absolute
# database path so the graph works no matter which directory launches the dev
# server.
graph = build_graph(Path(__file__).resolve().parents[1] / "db" / "Chinook_Sqlite.sqlite")


def sqlite_error():
    """Keep sqlite import localized in a type-compatible exception tuple."""
    import sqlite3
    return sqlite3.Error
