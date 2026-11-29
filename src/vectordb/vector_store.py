import os
import uuid
import zipfile
import re
import shutil
from typing import TYPE_CHECKING,List,Set,Dict,Any,Optional
import numpy as np
from src.utils.helpers import load_app_config

if TYPE_CHECKING:  # only needed for ingestion; keeps API start-up light
    from langchain_core.documents import Document

_VECTOR_STORE_INSTANCE=None


def ensure_vector_db_ready(persist_dir: str="./pdf_db/chromadb",zip_path: str = "./pdf_db.zip") -> bool:
    """
    Ensure the vector database exists locally. If absent, attempts extraction from local zip
    or download from cloud URL (for Render and similar cloud deployments).
    """
    sqlite_path = os.path.join(persist_dir,"chroma.sqlite3")
    if os.path.exists(sqlite_path) and os.path.getsize(sqlite_path) > 0:
        return True

    candidate_zips=[
        zip_path,
        "./pdf_db.zip",
        "./PDF_db.zip",
        "./PDF_DB.zip",
        "pdf_db.zip",
        "PDF_db.zip",
        "PDF_DB.zip",
        "../pdf_db.zip",
        "../PDF_db.zip"
    ]

    for czip in candidate_zips:
        if os.path.exists(czip) and os.path.getsize(czip)>1000:
            print(f"📦 Unzipping local database package from {czip}...")
            try:
                with zipfile.ZipFile(czip,"r") as zf:
                    zf.extractall(".")
                if not os.path.exists(persist_dir) and os.path.exists("./chromadb"):
                    os.makedirs("./pdf_db",exist_ok=True)
                    shutil.move("./chromadb","./pdf_db/chromadb")
                if os.path.exists(sqlite_path) and os.path.getsize(sqlite_path)>0:
                    print("✅ Vector database extracted successfully.")
                    return True
            except Exception as e:
                print(f"Extraction error for {czip}: {e}")

    cloud_url=os.getenv("VECTOR_DB_URL","")

    if cloud_url:
        print("🌐 Downloading vector database package from cloud storage...")
        target_zip="./pdf_db.zip"
        try:
            if "drive.google.com" in cloud_url:
                match=re.search(r"/d/([a-zA-Z0-9_-]+)",cloud_url) or re.search(r"id=([a-zA-Z0-9_-]+)",cloud_url)
                file_id=match.group(1) if match else None

                downloaded=False
                try:
                    import gdown
                    if file_id:
                        gdown.download(id=file_id,output=target_zip,quiet=False)
                    else:
                        gdown.download(cloud_url,target_zip,quiet=False)
                    if os.path.exists(target_zip) and os.path.getsize(target_zip)>1000:
                        downloaded=True
                except Exception:
                    pass

                if not downloaded and file_id:
                    import requests
                    direct_url=f"https://drive.google.com/uc?export=download&id={file_id}&confirm=t"
                    resp=requests.get(direct_url,stream=True,timeout=180)
                    with open(target_zip,"wb") as f:
                        for chunk in resp.iter_content(chunk_size=1024*1024):
                            if chunk:
                                f.write(chunk)
                    if os.path.exists(target_zip) and os.path.getsize(target_zip)>1000:
                        downloaded=True
            else:
                import requests
                resp=requests.get(cloud_url,stream=True,timeout=180)
                with open(target_zip, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1024*1024):
                        if chunk:
                            f.write(chunk)

            if os.path.exists(target_zip) and os.path.getsize(target_zip)>1000:
                with zipfile.ZipFile(target_zip, "r") as zf:
                    zf.extractall(".")
                if not os.path.exists(persist_dir) and os.path.exists("./chromadb"):
                    os.makedirs("./pdf_db", exist_ok=True)
                    shutil.move("./chromadb", "./pdf_db/chromadb")
                if os.path.exists(sqlite_path) and os.path.getsize(sqlite_path)>0:
                    print("✅ Cloud database downloaded and extracted successfully.")
                    return True
        except Exception as e:
            print(f"Cloud download failed: {e}")

    return False


class VectorStoreManager:
    """Manages ChromaDB persistent client, collections, queries, and document additions."""

    def __init__(self, persist_dir: str="./pdf_db/chromadb",collection_name: str = "Document__C"):
        self.persist_dir=persist_dir
        self.collection_name=collection_name
        self.client=None
        self.collection=None
        self._initialize()

    def _initialize(self):
        try:
            ensure_vector_db_ready(self.persist_dir)
            os.makedirs(self.persist_dir, exist_ok=True)
            import chromadb
            from chromadb.config import Settings
            settings=Settings(
                anonymized_telemetry=False,
                is_persistent=True,
                allow_reset=True
            )
            self.client=chromadb.PersistentClient(path=self.persist_dir,settings=settings)
            self.collection=self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"description": "PDF embedding document for RAG"}
            )
            count = self.collection.count()
            print(f"ChromaDB ready: collection='{self.collection_name}', items={count}")
        except Exception as e:
            print(f"Warning: ChromaDB initialization at {self.persist_dir}: {e}")
            self.client=None
            self.collection=None

    def get_indexed_sources(self)->Set[str]:
        """Fetch all unique source file paths currently stored in the collection."""
        if not self.collection:
            return set()
        try:
            indexed_sources=set()
            offset=0
            page_size=1000
            while True:
                results = self.collection.get(
                    include=["metadatas"],
                    limit=page_size,
                    offset=offset
                )
                metadatas=results.get("metadatas",[])
                indexed_sources.update(
                    m.get("source") for m in metadatas if m and "source" in m
                )
                if len(metadatas)<page_size:
                    break
                offset+=page_size
            return indexed_sources
        except Exception as e:
            print(f"Warning: Could not fetch indexed sources: {e}")
            return set()

    def delete_records(self,subject: Optional[str] = None) -> int:
        """Delete indexed records only; source documents on disk are never touched."""
        if not self.collection:
            return 0
        try:
            deleted=0
            offset=0
            page_size=1000
            while True:
                filters={"subject": subject} if subject else None
                results=self.collection.get(
                    where=filters,
                    include=[],
                    limit=page_size,
                    offset=offset
                )
                ids=results.get("ids",[])
                if not ids:
                    break
                self.collection.delete(ids=ids)
                deleted+=len(ids)
                if len(ids)<page_size:
                    break
            return deleted
        except Exception as e:
            raise RuntimeError(f"Could not delete vector records safely: {e}") from e

    def add_documents(self,documents: List["Document"],embeddings: np.ndarray,batch_size: int=500):
        """Add documents and embeddings in batches."""
        if not self.collection:
            raise RuntimeError("ChromaDB collection is not initialized.")
        if len(documents)!=len(embeddings):
            raise ValueError("Number of documents must match number of embeddings")
        if not documents:
            return

        for start in range(0,len(documents),batch_size):
            end=min(start+batch_size,len(documents))
            batch_docs=documents[start:end]
            batch_embeddings=embeddings[start:end]
            ids,metadatas,doc_texts,embedding_list=[],[],[],[]

            for i,(doc,embed) in enumerate(zip(batch_docs, batch_embeddings), start=start):
                doc_id=f"doc_{uuid.uuid4().hex[:8]}_{i}"
                ids.append(doc_id)
                meta=dict(doc.metadata or {})
                meta["content_length"] = len(doc.page_content)
                metadatas.append(meta)
                doc_texts.append(doc.page_content)
                embedding_list.append(embed.tolist() if hasattr(embed, "tolist") else list(embed))

            try:
                self.collection.add(
                    ids=ids,
                    embeddings=embedding_list,
                    metadatas=metadatas,
                    documents=doc_texts
                )
            except Exception as e:
                print(f"Error adding batch to vector store: {e}")

    def query_similarity(self,query_embedding: Any,n_results: int = 8,where: Optional[Dict[str, Any]]=None,where_document: Optional[Dict[str,Any]]=None) -> List[str]:
        """Query documents by vector similarity with dimensional safety."""
        if not self.collection:
            return []
        try:
            if isinstance(query_embedding,np.ndarray):
                query_embedding=query_embedding.tolist()

            if isinstance(query_embedding,list):
                if len(query_embedding)>0 and isinstance(query_embedding[0],list):
                    if len(query_embedding[0])>0 and isinstance(query_embedding[0][0],list):
                        formatted_embeddings=query_embedding[0]
                    else:
                        formatted_embeddings=query_embedding
                else:
                    formatted_embeddings=[query_embedding]
            else:
                formatted_embeddings=[[float(x) for x in query_embedding]]

            kwargs={
                "query_embeddings":formatted_embeddings,
                "n_results": n_results
            }
            if where:
                kwargs["where"]=where
            if where_document:
                kwargs["where_document"]=where_document

            results=self.collection.query(**kwargs)
            docs=results.get("documents",[[]])[0]
            return docs
        except Exception as e:
            print(f"Error querying vector store: {e}")
            return []

    def keyword_search(self,keyword: str,limit: int=8,where: Optional[Dict[str,Any]] = None,) -> List[str]:
        """Find indexed documents containing a keyword without loading an embedding model."""
        if not self.collection or not keyword.strip():
            return []
        try:
            results=self.collection.get(
                where=where,
                where_document={"$contains": keyword.strip()},
                include=["documents"],
                limit=limit
            )
            return [doc for doc in results.get("documents",[]) if doc]
        except Exception as e:
            print(f"Error searching vector store by keyword: {e}")
            return []

    # ------------------------------------------------------------------ #
    # Retrieval primitives used by src/retrieval/retriever.py
    # ------------------------------------------------------------------ #
    @property
    def distance_space(self) -> str:
        """Distance metric of the collection: 'l2' (Chroma default), 'cosine' or 'ip'."""
        if not self.collection:
            return "l2"
        try:
            meta=self.collection.metadata or {}
            space=meta.get("hnsw:space")
            if space:
                return str(space)
            cfg=getattr(self.collection,"configuration",None)
            if cfg:
                hnsw=(cfg.get("hnsw") if isinstance(cfg,dict) else getattr(cfg,"hnsw",None)) or {}
                space=hnsw.get("space") if isinstance(hnsw,dict) else getattr(hnsw,"space",None)
                if space:
                    return str(space)
        except Exception:
            pass
        return "l2"

    def similarity_from_distance(self,distance: float) -> float:
        """Convert a Chroma distance into a cosine-like similarity in [0, 1] (embeddings are unit length)."""
        space=self.distance_space
        if space=="cosine":
            sim=1.0-distance
        elif space=="ip":
            sim=1.0-distance
        else:  # squared L2 on unit vectors: d = 2 - 2*cos
            sim=1.0-distance/2.0
        return max(0.0,min(1.0,sim))

    def query_dense(self,query_embedding: Any,n_results: int=20,where: Optional[Dict[str,Any]]=None) -> List[Dict[str,Any]]:
        """Nearest-neighbour search. Returns [{id, text, metadata, distance}] best first."""
        if not self.collection:
            return []
        try:
            if isinstance(query_embedding,np.ndarray):
                query_embedding=query_embedding.tolist()
            if query_embedding and isinstance(query_embedding[0],(list,tuple)):
                query_embedding=list(query_embedding[0])
            kwargs: Dict[str,Any]={
                "query_embeddings":[query_embedding],
                "n_results":n_results,
                "include":["documents","metadatas","distances"],
            }
            if where:
                kwargs["where"]=where
            res=self.collection.query(**kwargs)
            ids=(res.get("ids") or [[]])[0]
            docs=(res.get("documents") or [[]])[0]
            metas=(res.get("metadatas") or [[]])[0]
            dists=(res.get("distances") or [[]])[0]
            hits=[]
            for i,doc in enumerate(docs):
                if not doc:
                    continue
                hits.append({
                    "id":ids[i] if i<len(ids) else f"dense_{i}",
                    "text":doc,
                    "metadata":(metas[i] if i<len(metas) else None) or {},
                    "distance":float(dists[i]) if i<len(dists) else 1.0,
                })
            return hits
        except Exception as e:
            print(f"Error in dense search: {e}")
            return []

    def search_contains(self,variants: List[str],limit: int=40,where: Optional[Dict[str,Any]]=None) -> List[Dict[str,Any]]:
        """
        Chunks containing ANY of the given strings (case variants of one term).
        Chroma's $contains is case-sensitive, so callers pass variants such as 'osi', 'OSI', 'Osi'.
        """
        if not self.collection:
            return []
        variants=[v for v in dict.fromkeys(v.strip() for v in variants) if v]
        if not variants:
            return []

        def run(document_filter: Dict[str,Any]) -> List[Dict[str,Any]]:
            kwargs: Dict[str,Any]={
                "where_document":document_filter,
                "include":["documents","metadatas"],
                "limit":limit,
            }
            if where:
                kwargs["where"]=where
            res=self.collection.get(**kwargs)
            ids=res.get("ids") or []
            docs=res.get("documents") or []
            metas=res.get("metadatas") or []
            return [
                {"id":ids[i] if i<len(ids) else f"kw_{i}","text":d,"metadata":(metas[i] if i<len(metas) else None) or {},"distance":None}
                for i,d in enumerate(docs) if d
            ]

        try:
            if len(variants)==1:
                return run({"$contains":variants[0]})
            return run({"$or":[{"$contains":v} for v in variants]})
        except Exception:
            hits: List[Dict[str,Any]]=[]
            for v in variants:
                try:
                    hits.extend(run({"$contains":v}))
                except Exception as e:
                    print(f"Error searching vector store by keyword: {e}")
            return hits


def get_vector_store() -> Optional[Any]:
    """
    Singleton getter with safe lazy initialisation.

    DATABASE_URL set   -> Postgres + pgvector (Neon, Supabase, ...)  see src/vectordb/pg_store.py
    DATABASE_URL empty -> local ChromaDB folder, exactly as before
    """
    global _VECTOR_STORE_INSTANCE
    if _VECTOR_STORE_INSTANCE is None:
        try:
            cfg=load_app_config()
            database_url=os.getenv("DATABASE_URL","").strip()
            if database_url:
                from src.vectordb.pg_store import PgVectorStore
                dimension=int((cfg.get("embeddings") or {}).get("dimension",384))
                store=PgVectorStore(database_url,dimension=dimension)
                if not store.collection:
                    return None  # try again on the next request instead of caching a broken store
                _VECTOR_STORE_INSTANCE=store
            else:
                p_dir=cfg.get("database",{}).get("persist_directory","./pdf_db/chromadb")
                c_name=cfg.get("database",{}).get("collection_name","Document__C")
                _VECTOR_STORE_INSTANCE=VectorStoreManager(persist_dir=p_dir, collection_name=c_name)
        except Exception as e:
            print(f"Failed to initialize vector store: {e.__class__.__name__}")
            return None
    return _VECTOR_STORE_INSTANCE


def get_subject_counts() -> Dict[str, int]:
    try:
        manager=get_vector_store()
        if not manager or not manager.collection:
            return {}
        total = manager.collection.count()
        return {"Total": total} if total>0 else {}
    except Exception:
        return {}