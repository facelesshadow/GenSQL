### 10-12-2026

Trying another coding agent (WTF)
Will do the tests tmrw

### 09-12-2026

- Introduced CODEX for making the first iteration of the graph. 
- It made so many arch changes that its not the same graph anymore.
- Midway through basic testing, its limit got exhausted. 1 MONTH. FUCKING ONE MONTH COOLDOWN. WHAT THE ACTUAL FUCK.
- Will code all this by hand, incremental coding / help from assistants. No coding agents. Cuz the way coding agents code, its fast and better, 
but the thing is not yours anymore. 
- Commiting all the larp for now, will clean up the repo tommorow. 
- Incremental coding | Inspired by &rarr; Deceptive Reasoning + Advanced Rag (PaperMind).


### 08-12-2026

- Improved the Architecture - Read Access of db to Schema Grounding Node, a schema sufficiency checker (and retry loop x n), a SQL Query Gen loop with read access to db, a SQL Query Checker (retry loop), Executor, Error Handler (retry loop).
- Read access given to both the nodes go through a Validity layer to make sure of few things - 
1. No SELECT *
2. No UPDATE / DELETE / INSERT / DROP or anything other than allowed.
3. Only limited number of rows being returned.
All this mostly for limiting input tokens and dodging unnecessary context (validity layer being a function which is called before query exec in the db tool)

Current input is assumed to be a DB with no corresponding documentation. 
In Future, IF documentation is to be incorporated along with DB, it will be as easy as adding another field to the graph state and maintaining it on various levels.
Final arch will include options for both. UI will make that clear too. 

### 07-12-2026

- OpenAI Key got stolen - 15 USD credits in negative. (Only used the key for papermind evals in August with GPT5. GPT6 Extensive Usage recorded on Oct 7 TToTT)
- Decided on the exact architecture inspired from MAC-SQL and other papers mentioned below.
- Added a test db to build the arch around.



### 06-12-2026

- Laid the foundation, Decided rough roadmap, measurables and outcomes.
- Decided on benchmarks.
- BUILD - TEST - DEPLOY - MONITOR -> Fast Iteration over perfect testing.(Building Reliable Agents | Langchain Academy)

To Do - 

Gotta look into suggested papers for architectural inspirations / advance Text2SQL methods | For both with and without documentation cases - 

- DIN-SQL – Understand decomposition.
- MAC-SQL – Understand multi-agent orchestration.
- CHESS – Understand schema retrieval and filtering.
- DAIL-SQL – Understand retrieval and candidate selection.
- PICARD – Understand constrained SQL generation.
- RESDSQL – Understand structured SQL generation.
- Spider 2.0 – Understand real-world challenges