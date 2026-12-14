import os

# Graceful ChromaDB import — fails on Python 3.14 due to Pydantic V1 incompatibility
try:
    import chromadb
    from chromadb.utils import embedding_functions
    CHROMADB_AVAILABLE = True
except Exception:
    CHROMADB_AVAILABLE = False

try:
    from .logger import setup_logger
    logger = setup_logger("KnowledgeBase")
except Exception:
    import logging
    logger = logging.getLogger("KnowledgeBase")


class KnowledgeBase:
    """
    Manages long-term memory using unified MemoryStore (SQLite/FTS5)
    with optional ChromaDB semantic vector search when available.
    """
    
    def __init__(self, db_path=None, use_chroma=True):
        from .memory_store import MemoryStore, resolve_tess_home
        self.memory_store = MemoryStore()
        if db_path is None:
            db_path = os.path.join(resolve_tess_home(), "vector_db")

        self.available = bool(use_chroma and CHROMADB_AVAILABLE)
        self.collection = None
        self.embedding_fn = None
        self.fallback_engine = None
        
        if not self.available:
            logger.info("Using unified SQLite MemoryStore (ChromaDB disabled or unavailable).")
            return
        
        try:
            self.client = chromadb.PersistentClient(path=db_path)
            self.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
            self.collection = self.client.get_or_create_collection(
                name="tess_knowledge",
                embedding_function=self.embedding_fn
            )
        except Exception as e:
            logger.error(f"ChromaDB init failed: {e}. Using unified SQLite MemoryStore.")
            self.available = False
        
    def _chunk_text(self, text, max_chars=1000, overlap=100):
        """Splits text into chunks of max_chars with overlap."""
        chunks = []
        start = 0
        text_len = len(text)
        
        while start < text_len:
            end = start + max_chars
            chunk = text[start:end]
            chunks.append(chunk)
            start += max_chars - overlap
            
        return chunks

    def learn_directory(self, path="."):
        """Recursively reads and indexes text files in the directory."""
        if not self.available:
             return "Deep learning disabled (ChromaDB missing). Only simple memory available."
            
        path = os.path.abspath(path)
        if not os.path.exists(path):
            return f"Error: Path {path} not found."
            
        logger.info(f"Indexing directory: {path}")
        count = 0
        
        text_extensions = {'.py', '.md', '.txt', '.json', '.js', '.html', '.css', '.c', '.cpp', '.h', '.java'}
        
        for root, _, files in os.walk(path):
            if "vector_db" in root or ".git" in root or "__pycache__" in root:
                continue
                
            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in text_extensions:
                    file_path = os.path.join(root, file)
                    try:
                        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                            content = f.read()
                            
                        if not content.strip():
                            continue
                            
                        chunks = self._chunk_text(content, max_chars=1500, overlap=150)
                        
                        ids = [f"{file_path}_{i}" for i in range(len(chunks))]
                        metadatas = [{"source": file_path, "chunk_index": i, "total_chunks": len(chunks)} for i in range(len(chunks))]
                        
                        self.collection.upsert(
                            documents=chunks,
                            ids=ids,
                            metadatas=metadatas
                        )
                        count += 1
                        print(f"Indexed: {file_path}")
                        
                    except Exception as e:
                        logger.error(f"Failed to index {file_path}: {e}")
                        
        return f"Successfully indexed {count} files in '{path}'."

    def search(self, query, n_results=3):
        """Semantic search for the query."""
        if self.available and self.collection:
            try:
                results = self.collection.query(
                    query_texts=[query],
                    n_results=n_results
                )
                
                output = ""
                if not results['documents']:
                    return "No matching knowledge found."
                    
                for i, doc in enumerate(results['documents'][0]):
                    meta = results['metadatas'][0][i]
                    source = meta.get('source', 'unknown')
                    output += f"\n--- [Source: {source}] ---\n{doc}\n"
                    
                return output
            except Exception as e:
                logger.error(f"Search error: {e}")
        
        # Unified SQLite FTS5 / LIKE search
        docs = self.memory_store.search_documents(query, limit=n_results)
        if docs:
            output = ""
            for doc in docs:
                source = doc.get("source", "memory")
                output += f"\n--- [Source: {source}] ---\n{doc.get('content', '')}\n"
            return output

        if self.fallback_engine:
             return "\n".join(self.fallback_engine.retrieve_context(query, limit=n_results))
             
        return "No matching knowledge found."

    def get_stats(self):
        """Returns statistics about the knowledge base."""
        stats = []
        ms_stats = self.memory_store.get_stats()
        stats.append(
            f"Unified Memory: {ms_stats['facts']} facts, "
            f"{ms_stats['episodes']} episodes, {ms_stats['documents']} docs"
        )
        if self.available and self.collection is not None:
            try:
                count = self.collection.count()
                stats.append(f"Vector DB: {count} chunks")
            except Exception:
                pass
        return "\n".join(stats)

    def store_memory(self, text, metadata=None):
        """Stores a conversation snippet or fact into MemoryStore and optional ChromaDB."""
        import time
        meta = metadata or {"type": "conversation", "timestamp": "unknown"}
        doc_id = f"mem_{int(time.time()*1000)}"
        source = str(meta.get("source") or meta.get("type") or "memory")
        self.memory_store.upsert_document(doc_id, text, source=source, metadata=meta)

        if meta.get("type") in ("session_summary", "episode", "distilled_summary"):
            self.memory_store.add_episode(str(meta.get("user_id") or "default"), text, metadata=meta)

        if self.available and self.collection is not None:
            try:
                self.collection.add(
                    documents=[text],
                    metadatas=[meta],
                    ids=[doc_id]
                )
            except Exception as e:
                logger.error(f"Failed to store vector memory: {e}")
        return True

    def search_memory(self, query, n_results=3):
        """Searches for conversation/memory items."""
        return self.search(query, n_results)
        

