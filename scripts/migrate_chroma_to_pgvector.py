"""
Copy your existing local ChromaDB collection into Postgres + pgvector.

    python scripts/migrate_chroma_to_pgvector.py                 # copy, then verify
    python scripts/migrate_chroma_to_pgvector.py --reset         # empty the Postgres table first
    python scripts/migrate_chroma_to_pgvector.py --verify-only   # only compare counts and test a query

- Reads DATABASE_URL from .env (or the environment).
- Embeddings are copied as they are, so nothing is re-embedded and no embedding model is loaded.
- Safe to re-run: rows keep their Chroma ids and existing ids are skipped, so an interrupted copy resumes.
- Your Chroma folder is only read, never modified.
"""
import argparse
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

from src.utils.helpers import load_app_config  # noqa: E402
from src.vectordb.pg_store import PgVectorStore  # noqa: E402


def open_chroma(path: str, name: str):
    import chromadb
    from chromadb.config import Settings

    client = chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))
    return client.get_collection(name)


def chroma_subject_counts(collection, page: int = 2000) -> Counter:
    counts: Counter = Counter()
    offset = 0
    while True:
        res = collection.get(include=["metadatas"], limit=page, offset=offset)
        metas = res.get("metadatas") or []
        for m in metas:
            counts[(m or {}).get("subject", "")] += 1
        if len(metas) < page:
            return counts
        offset += page


def copy_all(collection, store: PgVectorStore, batch: int) -> int:
    total = collection.count()
    copied, offset, started = 0, 0, time.time()
    while offset < total:
        res = collection.get(include=["documents", "metadatas", "embeddings"], limit=batch, offset=offset)
        ids = res.get("ids")
        docs = res.get("documents")
        metas = res.get("metadatas")
        embs = res.get("embeddings")
        if ids is None or len(ids) == 0:
            break
        if embs is None:
            raise SystemExit("This Chroma collection returned no embeddings. Cannot migrate without re-embedding.")
        rows = []
        for i, doc_id in enumerate(ids):
            meta = dict(metas[i] or {})
            vec = embs[i]
            if len(vec) != store.dimension:
                raise SystemExit(f"Embedding size {len(vec)} does not match embeddings.dimension={store.dimension} in config.yaml")
            rows.append((doc_id, str(meta.get("subject", "")), str(meta.get("source", "")), meta, docs[i] or "", vec))
        store.insert_raw(rows)
        copied += len(rows)
        offset += len(ids)
        rate = copied / max(time.time() - started, 0.001)
        print(f"  copied {copied:,}/{total:,}  ({rate:,.0f} rows/s)", flush=True)
    return copied


def verify(collection, store: PgVectorStore) -> bool:
    ok = True
    src_total, dst_total = collection.count(), store.count()
    print(f"\nTotals    chroma={src_total:,}  postgres={dst_total:,}  ->", "OK" if src_total == dst_total else "MISMATCH")
    ok &= src_total == dst_total

    src_subjects = chroma_subject_counts(collection)
    dst_subjects = Counter(dict(store._fetch("SELECT subject, count(*) FROM chunks GROUP BY subject")))
    bad = {k: (src_subjects[k], dst_subjects.get(k, 0)) for k in src_subjects if src_subjects[k] != dst_subjects.get(k, 0)}
    print("Subjects ", "all match" if not bad else f"MISMATCH {bad}")
    ok &= not bad

    sample = collection.get(include=["embeddings", "documents"], limit=1)
    if sample.get("ids") is not None and len(sample["ids"]):
        hits = store.query_dense(sample["embeddings"][0], n_results=1)
        good = bool(hits) and hits[0]["distance"] < 1e-3
        print("Vector test", f"nearest neighbour distance={hits[0]['distance']:.6f}" if hits else "no result", "->", "OK" if good else "FAILED")
        ok &= good
        word = next((w for w in sample["documents"][0].split() if w.isalpha() and len(w) > 4), "")
        if word:
            found = store.search_contains([word], limit=5)
            print(f"Keyword test  term='{word}' rows={len(found)} ->", "OK" if found else "FAILED")
            ok &= bool(found)

    size = store._fetch("SELECT pg_size_pretty(pg_total_relation_size('chunks'))")[0][0]
    print(f"Table size in Postgres: {size}")
    return ok


def main() -> None:
    cfg = load_app_config()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=(cfg.get("database") or {}).get("persist_directory", "./pdf_db/chromadb"))
    parser.add_argument("--collection", default=(cfg.get("database") or {}).get("collection_name", "Document__C"))
    parser.add_argument("--batch", type=int, default=500)
    parser.add_argument("--reset", action="store_true", help="delete all rows in the Postgres table before copying")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()

    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("DATABASE_URL is not set. Add it to .env first (see docs/DATABASE.md).")

    store = PgVectorStore(url, dimension=int((cfg.get("embeddings") or {}).get("dimension", 384)))
    if not store.collection:
        raise SystemExit("Could not connect to Postgres. Check DATABASE_URL (the server log above has the reason).")
    collection = open_chroma(args.source, args.collection)
    print(f"Source: {args.source} ({collection.count():,} chunks)   Target rows now: {store.count():,}")

    if not args.verify_only:
        if args.reset:
            print(f"Deleted {store.delete_records():,} existing rows")
        copied = copy_all(collection, store, args.batch)
        print(f"Finished copying {copied:,} chunks")

    sys.exit(0 if verify(collection, store) else 1)


if __name__ == "__main__":
    main()
