# OmniDoc-RAG

> **A study assistant for engineering students.** It is built from your course material: ask about any topic and get an exam-ready explanation, with the file and page behind every point.

FastAPI + ChromaDB backend, a Vite + React interface, and **NVIDIA NIM** models (Nemotron 3 Ultra, Lightning, Bolt and Laguna) with automatic fallback.

---

## What changed in v3

| Area | Before | Now |
|---|---|---|
| LLM | Groq (`langchain-groq`) | **NVIDIA NIM** through its OpenAI-compatible API, no LangChain at runtime |
| Interface | One 36 KB `index.html` plus Streamlit | **Vite + React** study notebook (`frontend/`), Streamlit removed. No chat bubbles, no model names, no API key field, no index statistics |
| Search | Case-sensitive substring match, first N rows returned | **Hybrid retrieval**: semantic (MiniLM embeddings) + BM25 keyword scoring, fused with Reciprocal Rank Fusion |
| Streaming | Whole answer collected, then sent | **True token streaming** with heartbeat and cancel on disconnect |
| Answers | One long template string | Chat-format prompt, `[S1]` citations, question-type aware structure |
| API key | Written into `os.environ` (shared between users) | Lives only on the server (`NVIDIA_API_KEY`). Students never see or enter it |

### Why answers are better

1. **Real semantic retrieval.** The old pipeline named its results "semantic" but never embedded the query. It only ran `$contains` lookups, which are case sensitive ("osi" missed "OSI") and return rows in storage order, not by relevance. v3 embeds the query with the same model used at ingestion (`all-MiniLM-L6-v2`), searches the vectors, runs a separate keyword search with BM25 scoring, and merges both rankings.
2. **Cited answers.** Retrieved passages are numbered `[S1]`, `[S2]`... and the model cites them. The UI turns each citation into a clickable chip that opens the exact passage, file name and page or slide.
3. **Better prompt.** Answers lead with the answer, then adapt to the question: definition, 10-mark explanation, comparison table, "list all", algorithm steps, code with output, numerical working. Key terms are bolded (the UI highlights them) and one `Exam tip` is added when it helps.
4. **Follow-up aware.** "Explain the fourth one" is rewritten into a standalone search query using the chat history before retrieval.
5. **Honest gaps.** If the notes only partly cover a question, the answer says which part is missing. If they do not cover it at all, the model is not called and the student is pointed to the right subject.
6. **Notes only by default.** Set `features.notes_only: false` in `config.yaml` to let answers add a short, clearly labelled "Beyond your notes" section.
7. **Nothing technical reaches students.** Model names, fallbacks, reasoning text, retrieval scores and API errors stay in the server log. Failures are shown as plain messages such as "The assistant is getting a lot of questions right now."

---

## Architecture

```text
Browser (React, Vite)
   │  POST /api/chat  (Server-Sent Events)
   ▼
FastAPI  api.py ── rate limit ── src/rag/pipeline.py
                                     │
        ┌────────────────────────────┼─────────────────────────────┐
        ▼                            ▼                             ▼
 follow-up rewrite           hybrid retrieval                 answer + suggestions
 (small fast model)          src/retrieval/retriever.py       src/llm/llm_client.py
                             1. expand_query (acronyms)        NVIDIA NIM, model chain:
                             2. dense search  (ChromaDB)       Ultra → Lightning → Bolt → Laguna
                             3. keyword search + BM25          circuit breaker, retries,
                             4. RRF fusion, de-duplication     reasoning kept separate
                             5. relevance gate
```

Events streamed to the browser: `status`, `sources`, `token`, `reset`, `followups`, `error`, `done`. Model, fallback and reasoning events are used inside the server only.

## Project layout

```text
OmniDoc-RAG/
├── api.py                  FastAPI server, SSE streaming, serves frontend/dist
├── main.py                 CLI: serve (default), ingest, test
├── config.yaml             models, engine profiles, retrieval and limits
├── render.yaml             Render blueprint (Python + Node build)
├── requirements.txt
├── frontend/               Vite + React app
│   ├── src/components/     Sidebar, Composer, Message, Sources, SubjectPicker, Preferences...
│   ├── src/hooks/          useChat (streaming state machine), useSettings
│   ├── src/lib/            SSE client, markdown helpers, storage
│   ├── src/styles/         design tokens and CSS
│   └── tests/              Node tests for the helpers
├── src/
│   ├── llm/                NVIDIA client
│   ├── retrieval/          hybrid retriever and relevance gate
│   ├── rag/                pipeline (retrieve, gate, answer, suggest)
│   ├── prompts/            system prompt and message builders
│   ├── vectordb/           ChromaDB wrapper, Postgres + pgvector store (pg_store.py)
│   ├── ingestion/ chunking/ embeddings/ utils/ api/
└── tests/                  Python tests
```

---

## Quick start

> Step-by-step from the unzipped folder to a running app, including Windows commands and troubleshooting: **[SETUP.md](SETUP.md)**. Run `python scripts/check_setup.py` at any time to see what is still missing.


You need Python 3.10+, Node.js 18+ (20 recommended) and an NVIDIA API key from <https://build.nvidia.com>.

```bash
git clone https://github.com/saicharan-r02/OmniDoc-RAG.git
cd OmniDoc-RAG

# 1. Python
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Key (server side only)
cp .env.example .env                 # then set NVIDIA_API_KEY=nvapi-...

# 3. Frontend
cd frontend && npm install && npm run build && cd ..

# 4. Run
python api.py                        # open http://localhost:10000
```

### Development with hot reload

```bash
python api.py                        # terminal 1: API on :10000
cd frontend && npm run dev           # terminal 2: UI on http://localhost:5173 (proxies /api)
```

The vector database is not part of the repository. Keep your existing `pdf_db/` folder next to `api.py`, or set `VECTOR_DB_URL` to a download link for `PDF_db.zip`.

## Screenshots

### Welcome screen — All Subjects
![Home](docs/screenshots/home.png)

### Subject picker
![Subject Picker](docs/screenshots/workflow.png)

### Machine Learning — Subject context & sample questions
![ML Subject](assets/ml-subject.png)

### Machine Learning — Exam-ready response with citations
![ML Response](assets/ml-response.png)

### Neural Networks & Deep Learning — Detailed response
![DL Response](assets/dl-response.png)

### DBMS — Normalization answer with sources
![DBMS Response](assets/dbms-response.png)

### Computer Networks — OSI model (all sources expanded)
![CN OSI Result](docs/screenshots/result.png)

### Anti-hallucination relevance gate
![Relevance Gate](docs/screenshots/relevance-gate.png)

### Chat history sidebar
![Chat History](assets/chat-history.png)

### Settings / Preferences modal
![Dashboard](docs/screenshots/dashboard.png)

### Light mode interface
![Light Mode](docs/screenshots/main-interface.png)

---

## Database

By default the notes live in a local ChromaDB folder (`pdf_db/`). To keep them in a hosted **PostgreSQL + pgvector** database instead (Neon or Supabase), set `DATABASE_URL` in `.env` and run the one-time copy:

```bash
python scripts/migrate_chroma_to_pgvector.py
```

The data then survives redeploys and `PDF_db.zip` is no longer needed. Remove `DATABASE_URL` to go back to the folder. Full steps, provider limits and the schema are in [docs/DATABASE.md](docs/DATABASE.md).

## Configuration

Everything lives in [`config.yaml`](config.yaml). The NVIDIA section:

```yaml
llm:
  base_url: "https://integrate.api.nvidia.com/v1"
  api_key_env: "NVIDIA_API_KEY"
  default_engine: "auto"
  temperature: 0.2
  max_tokens: 4096
  models:
    - id: "nvidia/nemotron-3-ultra-550b-a55b"        # deep
    - id: "nvidia/nemotron-3.5-lightning-30b-a3b"    # balanced
    - id: "nvidia/nemotron-3.5-bolt-e4b"             # fast
    - id: "poolside/laguna-xs-2.1"                   # code
  engines:
    auto:     { models: [ultra, lightning, bolt, laguna] }   # tried in order
    deep:     { models: [ultra, lightning, bolt] }
    balanced: { models: [lightning, bolt, ultra] }
    fast:     { models: [bolt, lightning] }
    code:     { models: [laguna, ultra, lightning] }
```

- **Model profiles.** The first model in a chain is tried first. On a rate limit, missing model, timeout or 5xx the next one takes over, and a failed model is skipped for `circuit_cooldown_seconds`. `llm.default_engine` picks the chain. Students are never shown this.
- **Extra request fields.** If a model needs special parameters, add `extra_body: {...}` under it. They are merged into the request.
- **Reasoning models.** Text sent as `reasoning_content`, `reasoning` or inline `<think>` tags is separated from the answer and discarded.
- **Keys.** Only `NVIDIA_API_KEY` on the server is used. There is no key field in the interface.
- **Offline fallback.** Set `llm.local_fallback.enabled: true` to fall back to a local Ollama server.
- **Retrieval.** `retrieval.dense.enabled: false` runs keyword-only search, useful on servers with very little RAM (the embedding model needs roughly 400 MB).
- **Public deployments.** `limits.requests_per_minute` rate-limits each client IP so a shared key cannot be drained.

## API

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | `{"status": "ok", "ready": true}`, nothing else |
| `/api/subjects` | GET | Subjects by category with sample questions |
| `/api/chat` | POST | Server-Sent Events stream |
| `/api/admin/status` | GET | Owner diagnostics: chunk count, models, key and search status. Only works when `ADMIN_TOKEN` is set, sent as the `x-admin-token` header |

```bash
curl -N -X POST http://localhost:10000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "Explain the OSI model", "subject": "CN Notes", "history": []}'
```

## Ingestion

```bash
python main.py --mode ingest                                      # new files only
python main.py --mode ingest --subject "CN Notes" --rebuild       # one subject
python main.py --mode ingest --rebuild                            # everything
python create_db_zip.py                                           # package pdf_db for cloud hosting
```

Queries must use the same embedding model as ingestion. If you change `embeddings.model_name` in `config.yaml`, rebuild the database.

## Deploy on Render

`render.yaml` builds the Python dependencies and the React app in one service (Render's Python runtime includes Node and npm).

1. Push the repo to GitHub and create a **Blueprint** or **Web Service** from it.
2. Set `NVIDIA_API_KEY`. Set `VECTOR_DB_URL` if the vector database is hosted as a ZIP. Optionally set `ADMIN_TOKEN` to enable `/api/admin/status`.
3. Deploy. Health check path: `/api/health`.

After your first local `npm install`, commit `frontend/package-lock.json` and change `npm install` to `npm ci` in `render.yaml` for reproducible builds.

## Testing

```bash
python main.py --mode test          # or: python -m unittest discover tests -v
cd frontend && npm test             # helper tests (SSE parser, markdown, storage)
```

The Python suite covers the NVIDIA client against a local mock server (streaming, fallback, rate limits, mid-stream failure, reasoning separation), hybrid retrieval and the relevance gate with an in-memory ChromaDB stand-in, the pipeline, and the rate limiter.

## Troubleshooting

Students only see friendly messages, so use the server log or the admin endpoint to find the cause:

```bash
curl -H "x-admin-token: $ADMIN_TOKEN" https://your-app.onrender.com/api/admin/status
```

| Symptom | Fix |
|---|---|
| "The study assistant is not available right now" | `NVIDIA_API_KEY` is missing or rejected, or none of the configured models exist for the key. The log line starts with `LLM failure`; compare the model ids in `config.yaml` with <https://build.nvidia.com> |
| "The assistant is getting a lot of questions" | NVIDIA rate limit on every model in the chain. Wait, or lower `limits.requests_per_minute` |
| Admin status shows `dense_search: false` | `sentence-transformers` or `torch` failed to load. Check the log; keyword search keeps working |
| Page says "The API is running" | Run `cd frontend && npm install && npm run build` |
| Slow first answer after deploy | The embedding model loads in the background at start-up and the first request may wait for it |

## License

Built for engineering students and educators. Powered by FastAPI, ChromaDB, Sentence-Transformers, React, Vite and NVIDIA NIM.
