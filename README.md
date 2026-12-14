# OmniDoc-RAG

> **A study assistant for engineering students.** Ask about any topic in your course material and get an exam-ready explanation, with the exact file and page behind every point.

[[https://img.shields.io/badge/Live%20Demo-omnidoc--rag.onrender.com-10b981?style=for-the-badge]](https://omnidoc-rag.onrender.com)
[https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square]
[https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square]
[https://img.shields.io/badge/Frontend-React%20%2B%20Vite-61dafb?style=flat-square]
[https://img.shields.io/badge/LLM-NVIDIA%20NIM-76b900?style=flat-square]

**[Try the live app →](https://omnidoc-rag.onrender.com)**  
*Sample prompts to test:* `"Explain the OSI model"` · `"Compare 1NF, 2NF, and 3NF"` · `"Explain quantum teleportation"` *(triggers the anti-hallucination relevance gate)*

---

## Highlights

- **Hybrid Retrieval + RRF:** Embeds queries with `all-MiniLM-L6-v2` for dense vector search, runs BM25 keyword scoring in parallel, and merges both rankings with Reciprocal Rank Fusion.
- **Verifiable `[S1]` Citations:** Retrieved passages are numbered and cited inline; clicking any citation chip opens the exact source passage, file name, and page or slide.
- **Exam-Ready Structure:** Answers lead with the core point and adapt to the question type (definition, 10-mark explanation, comparison table, algorithm steps, code with output, or numerical working), with key terms highlighted and an optional `Exam tip`.
- **Follow-Up Aware:** Rewrites context-dependent follow-ups (e.g., *"Explain the fourth one"*) into standalone search queries using conversation history before retrieval.
- **Anti-Hallucination Relevance Gate:** Flags partial coverage honestly. If course notes don't cover a topic, the LLM is skipped and the student is pointed to the right subject.
- **Resilient NVIDIA NIM Chain:** Streams tokens over SSE through a fallback chain (`Ultra → Lightning → Bolt → Laguna`) with circuit breaking, retries, and server-side-only `NVIDIA_API_KEY` handling.
- **Student-Safe UX:** Model names, fallback events, reasoning traces (`<think>`), retrieval scores, and API errors stay in server logs—students only see clean, plain-language messages.

<details>
<summary><strong>What changed in v3</strong> (migration from Groq / Streamlit)</summary>

| Area | Before | Now |
|---|---|---|
| LLM | Groq (`langchain-groq`) | **NVIDIA NIM** via OpenAI-compatible API, no LangChain at runtime |
| Interface | Single 36 KB `index.html` + Streamlit | **Vite + React** study notebook (`frontend/`), Streamlit removed |
| Search | Case-sensitive substring match, storage order | **Hybrid retrieval**: MiniLM embeddings + BM25 + Reciprocal Rank Fusion |
| Streaming | Buffered full response | **True token streaming** with heartbeat and cancel-on-disconnect |
| Answers | One long template string | Chat-format prompt, `[S1]` citations, question-type aware structure |
| API key | Written into `os.environ` (shared) | Server-only (`NVIDIA_API_KEY`); never exposed to the client |

</details>

---

## Architecture

```mermaid
flowchart TB
    UI["Browser (React + Vite)"] -->|POST /api/chat SSE| API["FastAPI (api.py) + Rate Limiter"]
    API --> Pipe["RAG Pipeline (src/rag/pipeline.py)"]
    Pipe --> Rewrite["Follow-up Rewrite (fast model)"]
    Pipe --> Ret["Hybrid Retriever (src/retrieval/retriever.py)<br/>1. Query expansion (acronyms)<br/>2. Dense search (ChromaDB / pgvector)<br/>3. Keyword search + BM25<br/>4. RRF fusion & deduplication<br/>5. Relevance gate"]
    Pipe --> LLM["NVIDIA NIM Client (src/llm/llm_client.py)<br/>Ultra → Lightning → Bolt → Laguna<br/>Circuit breaker, retries, reasoning stripped"]
```

Events streamed to the browser: `status`, `sources`, `token`, `reset`, `followups`, `error`, `done`. Model, fallback, and reasoning events remain server-side only.

## Project Layout

```text
OmniDoc-RAG/
├── api.py                  FastAPI server, SSE streaming, serves frontend/dist
├── main.py                 CLI: serve (default), ingest, test
├── config.yaml             Models, engine profiles, retrieval, and limits
├── render.yaml             Render blueprint (Python + Node build)
├── requirements.txt
├── frontend/               Vite + React app
│   ├── src/components/     Sidebar, Composer, Message, Sources, SubjectPicker, Preferences...
│   ├── src/hooks/          useChat (streaming state machine), useSettings
│   ├── src/lib/            SSE client, markdown helpers, storage
│   ├── src/styles/         Design tokens and CSS
│   └── tests/              Node tests for helpers
├── src/
│   ├── llm/                NVIDIA NIM client
│   ├── retrieval/          Hybrid retriever and relevance gate
│   ├── rag/                Pipeline (retrieve, gate, answer, suggest)
│   ├── prompts/            System prompt and message builders
│   ├── vectordb/           ChromaDB wrapper & Postgres + pgvector store (pg_store.py)
│   └── ingestion/          Document loaders, chunking, embeddings, utils, api helpers
└── tests/                  Python tests
```

---

## Quick Start

> For step-by-step instructions (including Windows commands and troubleshooting), see **[SETUP.md](SETUP.md)**. Run `python scripts/check_setup.py` at any time to check your environment.

**Prerequisites:** Python 3.10+, Node.js 18+ (20 recommended), and an NVIDIA API key from <https://build.nvidia.com>.

```bash
git clone [https://github.com/saicharan-r02/OmniDoc-RAG.git](https://github.com/saicharan-r02/OmniDoc-RAG.git)
cd OmniDoc-RAG

# 1. Python environment
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Environment variables (server-side only)
cp .env.example .env                 # Set NVIDIA_API_KEY=nvapi-...

# 3. Build frontend
cd frontend && npm install && npm run build && cd ..

# 4. Run
python api.py                        # Open http://localhost:10000
```

**Vector database options:**
- Place an existing `pdf_db/` folder next to `api.py`,
- Set `VECTOR_DB_URL` to a download link for `PDF_db.zip`, **or**
- Ingest your own course PDFs from scratch with `python main.py --mode ingest`.

### Development with Hot Reload

```bash
python api.py                        # Terminal 1: API on :10000
cd frontend && npm run dev           # Terminal 2: UI on http://localhost:5173 (proxies /api)
```

---

## Screenshots

| Home — All Subjects | Exam-Ready Response with Citations | Anti-Hallucination Relevance Gate |
|---|---|---|
| [docs/screenshots/home.png] | [assets/ml-response.png] | [docs/screenshots/relevance-gate.png] |

<details>
<summary><strong>More screenshots</strong> (Subject Picker, DL, DBMS, CN, History, Settings, Light Mode)</summary>

### Subject Picker
[docs/screenshots/workflow.png]

### Machine Learning — Subject Context & Sample Questions
[assets/ml-subject.png]

### Neural Networks & Deep Learning — Detailed Response
[assets/dl-response.png]

### DBMS — Normalization Answer with Sources
[assets/dbms-response.png]

### Computer Networks — OSI Model (All Sources Expanded)
[docs/screenshots/result.png]

### Chat History Sidebar
[assets/chat-history.png]

### Settings / Preferences Modal
[docs/screenshots/dashboard.png]

### Light Mode Interface
[docs/screenshots/main-interface.png]

</details>

---

## Database

By default, notes live in a local ChromaDB folder (`pdf_db/`). To use a hosted **PostgreSQL + pgvector** database (Neon or Supabase) so data survives redeploys without `PDF_db.zip`, set `DATABASE_URL` in `.env` and run the one-time migration:

```bash
python scripts/migrate_chroma_to_pgvector.py
```

Remove `DATABASE_URL` to switch back to the local folder. Full steps, provider limits, and schema details are in [docs/DATABASE.md](docs/DATABASE.md).

---

## Configuration

All settings live in [`config.yaml`](config.yaml):

```yaml
llm:
  base_url: "[https://integrate.api.nvidia.com/v1](https://integrate.api.nvidia.com/v1)"
  api_key_env: "NVIDIA_API_KEY"
  default_engine: "auto"
  temperature: 0.2
  max_tokens: 4096
  models:
    ultra:
      id: "nvidia/nemotron-3-ultra-550b-a55b"
    lightning:
      id: "nvidia/nemotron-3.5-lightning-30b-a3b"
    bolt:
      id: "nvidia/nemotron-3.5-bolt-e4b"
    laguna:
      id: "poolside/laguna-xs-2.1"
  engines:
    auto:     { models: [ultra, lightning, bolt, laguna] }   # tried in order
    deep:     { models: [ultra, lightning, bolt] }
    balanced: { models: [lightning, bolt, ultra] }
    fast:     { models: [bolt, lightning] }
    code:     { models: [laguna, ultra, lightning] }
```

- **Model profiles & fallback:** Models are tried in chain order. On rate limits, missing models, timeouts, or 5xx errors, the next model takes over and the failed one enters cooldown (`circuit_cooldown_seconds`).
- **Extra request fields:** Add `extra_body: {...}` under any model to merge custom parameters into its requests.
- **Reasoning models:** `reasoning_content`, `reasoning`, and inline `<think>` blocks are stripped before streaming to the student.
- **Notes-only mode:** Enabled by default. Set `features.notes_only: false` in `config.yaml` to allow a clearly labeled *"Beyond your notes"* section.
- **Offline fallback:** Set `llm.local_fallback.enabled: true` to fall back to a local Ollama server.
- **Low-RAM mode:** Set `retrieval.dense.enabled: false` to run keyword-only search (saves ~400 MB RAM used by the embedding model).
- **Rate limiting:** `limits.requests_per_minute` rate-limits each client IP on public deployments.

---

## API

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | `GET` | Returns `{"status": "ok", "ready": true}` |
| `/api/subjects` | `GET` | Subjects grouped by category with sample questions |
| `/api/chat` | `POST` | Server-Sent Events stream |
| `/api/admin/status` | `GET` | Owner diagnostics (chunk count, models, key & search status). Requires `ADMIN_TOKEN` via `x-admin-token` header |

```bash
curl -N -X POST [https://omnidoc-rag.onrender.com/api/chat](https://omnidoc-rag.onrender.com/api/chat) \
  -H "Content-Type: application/json" \
  -d '{"question": "Explain the OSI model", "subject": "CN Notes", "history": []}'
```

---

## Ingestion

```bash
python main.py --mode ingest                                      # new files only
python main.py --mode ingest --subject "CN Notes" --rebuild       # one subject
python main.py --mode ingest --rebuild                            # everything
python create_db_zip.py                                           # package pdf_db for cloud hosting
```

Queries must use the same embedding model as ingestion. If you change `embeddings.model_name` in `config.yaml`, rebuild the database.

---

## Deploy on Render

`render.yaml` builds both the Python backend and the React frontend in a single Web Service.

1. Push the repo to GitHub and create a **Blueprint** or **Web Service** from it.
2. Set `NVIDIA_API_KEY`. Set `VECTOR_DB_URL` if hosting the vector DB as a ZIP (or `DATABASE_URL` for pgvector). Optionally set `ADMIN_TOKEN` to enable `/api/admin/status`.
3. Deploy with health check path `/api/health`.

After your first local `npm install`, commit `frontend/package-lock.json` and switch `npm install` to `npm ci` in `render.yaml` for reproducible builds.

---

## Testing

```bash
python main.py --mode test          # or: python -m unittest discover tests -v
cd frontend && npm test             # helper tests (SSE parser, markdown, storage)
```

The Python suite covers the NVIDIA client against a local mock server (streaming, fallback, rate limits, mid-stream failure, reasoning separation), hybrid retrieval and the relevance gate with an in-memory ChromaDB stand-in, the pipeline, and the rate limiter.

---

## Troubleshooting

Students only see friendly error messages, so check server logs or `/api/admin/status` to diagnose issues:

```bash
curl -H "x-admin-token: $ADMIN_TOKEN" [https://omnidoc-rag.onrender.com/api/admin/status](https://omnidoc-rag.onrender.com/api/admin/status)
```

| Symptom | Fix |
|---|---|
| `"The study assistant is not available right now"` | `NVIDIA_API_KEY` is missing/rejected, or configured model IDs aren't available for your key. Check `LLM failure` in logs and verify model IDs at <https://build.nvidia.com> |
| `"The assistant is getting a lot of questions"` | NVIDIA rate limit hit across the model chain. Wait or lower `limits.requests_per_minute` |
| Admin status shows `dense_search: false` | `sentence-transformers` or `torch` failed to load; keyword search continues as fallback |
| Page says `"The API is running"` | Build the frontend: `cd frontend && npm install && npm run build` |
| Slow first answer after deploy | Embedding model loads in the background on startup; the first request waits for it |

---
## Acknowledgments

Built for engineering students and educators. Powered by FastAPI, ChromaDB, Sentence-Transformers, React, Vite, and NVIDIA NIM.
