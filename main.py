"""Command-line entry point for the LangGraph Text2SQL agent."""

from __future__ import annotations

import argparse
from pathlib import Path

from gensql import build_graph


def main() -> None:
    parser = argparse.ArgumentParser(description="Guarded LangGraph Text2SQL agent")
    parser.add_argument("question")
    parser.add_argument("--db", default="db/Chinook_Sqlite.sqlite")
    parser.add_argument("--model", default="gemma4:e4b")
    parser.add_argument("--ollama-url", default=None)
    parser.add_argument("--max-rows", type=int, default=100)
    args = parser.parse_args()
    graph = build_graph(Path(args.db), model_name=args.model, ollama_base_url=args.ollama_url, max_rows=args.max_rows)
    result = graph.invoke({"question": args.question, "chat_history": [], "schema_messages": [], "query_messages": []})
    print(result["final_answer"])


if __name__ == "__main__":
    main()
