# Moving the notes database from a folder to PostgreSQL

OmniDoc-RAG keeps every chunk of your notes (text, page, subject and its 384-number embedding) in a vector database.
Until now that was ChromaDB in the `pdf_db/` folder, which has to be zipped and downloaded on every deploy.
With a hosted **PostgreSQL + pgvector** database the data lives on its own server, survives redeploys and needs no zip.

## Which database

Use **PostgreSQL with the pgvector extension**.

| Option | Verdict |
|---|---|
| **PostgreSQL + pgvector** | Recommended. One database holds the text, metadata and vectors, with similarity search and full-text search built in. Free hosted plans exist. |
| SQLite | Still a file on the server's disk, so the deploy problem stays. It has no vector search without extra extensions. ChromaDB already uses SQLite internally. |
| MySQL / other SQL | No practical vector similarity search on the usual free hosts, so semantic search would be lost. |

### Where to host it (checked November 2026, confirm on the provider's pricing page)

| Provider | Free plan | Notes |
|---|---|---|
| **Neon** (recommended) | 1 GB storage per project, 100 compute hours a month, pgvector included, no expiry | Compute sleeps after 5 minutes idle. The first question after a pause can take a few hundred milliseconds longer. |
| Supabase | 500 MB per project | Project is paused after about a week of low activity, which would break the app until you resume it. |

Size estimate for about 36,000 chunks: roughly 150 to 250 MB including indexes. The migration script prints the exact size.

## One-time migration

1. **Create the database.** On <https://neon.com> create a project. Pick the region closest to your Render service (Singapore for a service in Singapore). Copy the connection string. It looks like
   `postgresql://user:password@ep-xxxx-pooler.region.aws.neon.tech/neondb?sslmode=require`
   and must keep `sslmode=require`. The pooled host (`-pooler`) works.
2. **Install and configure.** From the project folder:
   ```bash
   pip install -r requirements.txt          # adds psycopg
   ```
   Add the line to your `.env`:
   ```
   DATABASE_URL=postgresql://user:password@ep-xxxx-pooler.region.aws.neon.tech/neondb?sslmode=require
   ```
3. **Copy the existing notes.** Keep your `pdf_db/` folder in place and run:
   ```bash
   python scripts/migrate_chroma_to_pgvector.py
   ```
   It creates the table and indexes, copies every chunk with its embedding (nothing is re-embedded), then verifies
   the totals, the per-subject counts, one vector search and one keyword search. It is safe to re-run, and an
   interrupted copy resumes. Use `--verify-only` to re-check, and `--reset` to empty the table first.
4. **Start the app** with `python api.py`. The log should say `PgVectorStore ready: chunks=...`. Ask a question in a subject.
5. **Deploy.** In Render add the environment variable `DATABASE_URL` (same value). You can now remove `VECTOR_DB_URL`
   and stop committing `PDF_db.zip`. Redeploy.

**Rollback:** remove `DATABASE_URL`. The app goes back to the local `pdf_db/` folder with no other change.

## Adding new notes later

With `DATABASE_URL` set, ingestion writes straight to Postgres:

```bash
python main.py --mode ingest                                   # new files only
python main.py --mode ingest --subject "CN Notes" --rebuild    # re-index one subject
```

## What is stored

One table, `chunks`:

| Column | Content |
|---|---|
| `id` | chunk id (kept from ChromaDB during migration) |
| `subject`, `source` | subject name and the file path of the note |
| `metadata` | JSON with page or slide number and other details |
| `content` | the chunk text |
| `embedding` | `vector(384)`, produced by `all-MiniLM-L6-v2` |
| `tsv` | generated full-text search column, GIN indexed |

## How search works on Postgres

- **Semantic:** exact cosine search (`embedding <=> query`). At this size an exact scan takes milliseconds and always
  returns the true best chunks, even when filtered to one subject. An approximate (HNSW) index can miss results
  when a filter keeps only 3% of the rows, so none is created.
- **Keyword:** Postgres full-text search, case-insensitive and stemmed (`layers` finds `layer`). All search terms go in a
  single query, because each query to a hosted database is a network round trip.
- Results are merged and ranked by the same retrieval code as before.

## Changing the embedding model later

`embeddings.dimension` in `config.yaml` sets the vector size when the table is created. If you change the embedding
model, set the new dimension, empty the table (`--reset` or `DROP TABLE chunks`) and re-ingest.

## Security

- `DATABASE_URL` contains the password. Keep it in `.env` and in the host's environment variables only, never in Git.
- If it ever leaks, reset the password in the Neon dashboard and update the variable.
- The app never writes the connection string to its logs.
