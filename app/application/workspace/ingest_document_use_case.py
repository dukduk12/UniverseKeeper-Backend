from typing import Dict, Any
from app.infra.pipeline.pipeline_service import (
    extract_text_node,
    chunk_text_node,
    extract_graph_node,
    load_to_neo4j_node,
    load_to_chromadb_node,
    PipelineState
)

class IngestDocumentUseCase:
    def execute(self, file_name: str, file_bytes: bytes, mode: str = "all") -> Dict[str, Any]:
        """Runs the ingestion pipeline in-memory with optional mode (graph / vector / all)."""
        print(f"\n--- [Clean-Arch UseCase] Ingesting document: {file_name} (mode: {mode}) ---")
        
        state: PipelineState = {
            "file_name": file_name,
            "file_bytes": file_bytes,
            "raw_text": "",
            "chunks": [],
            "entities": [],
            "relationships": [],
            "loaded_success": False
        }
        
        # 1. Extract Text
        state.update(extract_text_node(state))
        
        # 2. Chunk Text
        state.update(chunk_text_node(state))
        
        # 3. Ingest Graph context (Neo4j)
        if mode in ("graph", "all"):
            state.update(extract_graph_node(state))
            load_to_neo4j_node(state)
            
        # 4. Ingest Vector context (ChromaDB)
        if mode in ("vector", "all"):
            load_to_chromadb_node(state)
            
        state["loaded_success"] = True
        
        return {
            "title": file_name,
            "chunks_count": len(state.get("chunks", [])),
            "entities_count": len(state.get("entities", [])),
            "relationships_count": len(state.get("relationships", [])),
            "loaded_success": state.get("loaded_success", False)
        }

