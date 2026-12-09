# Improvements and deliberate deviations

## Deviations from the requested architecture

1. **Query verification combines deterministic and model checks.** Before the LLM judges whether a query answers the question, the verifier applies the validity layer and runs `EXPLAIN QUERY PLAN`. This catches syntax errors and nonexistent tables/columns deterministically rather than trusting a model to spot them.
2. **The schema verifier uses a JSON verdict rather than a free-form response.** This makes the routing decision (`sufficient` or retry) machine-readable. Invalid JSON is treated conservatively as a failed verification. It also has a deterministic minimum contract: a grounding must identify tables and columns, so a direct answer cannot accidentally pass as schema.
3. **The DB tool returns JSON rather than raw Python values.** Tool results are stable, readable by the model, and easy to log.
4. **Retries are capped at three total attempts, including the initial attempt.** This matches the usual meaning of “tries 3 times”; it avoids four total model attempts from interpreting “3 retries” literally.
5. **The final execution result is currently JSON.** Presentation/summarisation is intentionally left out, since the requested error-handling layer and final response layer are future work.

## Improvements included

1. **True read-only SQLite connection.** The database is opened using `mode=ro`, so writes remain impossible even if a guard were bypassed.
2. **Authoritative schema anchor.** Each schema-grounding pass fetches SQLite metadata through the validity layer and carries a compact table/column/foreign-key catalog into SQL generation. The LLM still narrows and explains the relevant subset, but it cannot rely solely on its pretrained memory for table or column names. The catalog deliberately avoids raw DDL to keep local-model context and latency manageable.
3. **Central validity layer.** Both agent tools and final execution invoke the same validator. It rejects comments and multiple statements, only permits `SELECT`/`WITH`, blocks common mutating/admin statements, blocks `SELECT *` and `table.*`, and adds or clamps a row `LIMIT`.
4. **Separate agent transcripts.** `schema_messages` and `query_messages` are separate LangGraph state fields. The query generator never receives schema-grounding tool traffic.
5. **Bounded tool calling.** Each agent has at most eight tool-call rounds, preventing an unbounded exploration loop.
6. **No new SQL parser dependency.** The first implementation uses strict lexical guards plus SQLite `EXPLAIN QUERY PLAN`. A production version should replace/enhance lexical parsing with an AST parser such as SQLGlot for dialect-aware enforcement.
7. **Focused tests for the validity layer.** Tests cover automatic limits and the major prohibited query classes.

## Next recommended additions

- Add the requested executor error-handling/retry node, distinguishing transient DB errors from invalid SQL.
- Add structured output / constrained decoding support once the selected Ollama model is verified for it.
- Add a result-answering node that turns execution rows into a concise natural-language answer.
- Add table/column allowlists and query cost/time limits for larger or production databases.
- Add integration tests with a running Ollama instance and benchmark questions.
