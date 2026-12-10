# GenSQL
Prod Grade Text2SQL in Development

## Run the LangGraph agent

From the project directory, using the existing environment:

```powershell
..\.genx\Scripts\python.exe main.py "Which five artists have the most tracks?"
```

The default model is `gemma4:e4b`, as configured in `main.py`. Use `--model <installed-model>` if the local Ollama server has a differently named tag. The agent reads `db/Chinook_Sqlite.sqlite` by default.

### LangGraph Studio

`langgraph.json` is at the project root and exports the compiled `text2sql` graph. The existing `.genx` environment already contains the local-development server. From the project root, run:

```powershell
..\.genx\Scripts\langgraph.exe dev --no-browser --no-reload --allow-blocking
```

Then open the Studio URL printed in the terminal (normally `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`). `--no-reload` is required with the current Python 3.14 `.genx` environment: reload mode fails while spawning a Windows worker. You can remove that flag after moving Studio to a supported Python 3.11–3.13 environment.

The local Ollama server must be running before starting a run in Studio.

The graph contains schema grounding and verification (up to three total attempts), SQL generation and verification (up to three total attempts), and final execution. `schema_messages` and `query_messages` are intentionally independent transcripts, while both agents receive the user chat history.

Run the safety tests with:

```powershell
..\.genx\Scripts\python.exe -m pytest -q
```

See [Improvements.md](Improvements.md) for design decisions, deviations, and next steps.
